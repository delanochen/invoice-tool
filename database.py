"""PostgreSQL connection boundary for the existing SQL application.

PostgreSQL is the only supported backend in every environment.  The adapter
still translates a reviewed subset of the application's historical SQL syntax;
that translation is part of the active PostgreSQL path, not a second database
backend. Unsupported DDL and schema introspection fail closed. SQL
literals/comments are never rewritten as SQL tokens.
"""
import os
import re
from datetime import date, datetime
from decimal import Decimal

SCHEMA_VERSION = '0252-compat-v2'
REQUIRED_PRODUCTION_TABLES = {
    'bank_accounts', 'employee_salary_agreements', 'employee_advances',
    'employee_payment_orders', 'payment_order_sources', 'payment_order_events',
    'employee_advance_applications', 'bank_transactions', 'assets',
    'asset_events', 'asset_photos',
    'quotations', 'commercial_documents', 'commercial_document_rates',
}
REQUIRED_PRODUCTION_COLUMNS = {
    ('employee_payment_orders', 'external_transaction_id'),
    ('employee_payment_orders', 'sync_source'),
    ('employee_payment_orders', 'sync_status'),
    ('employee_advances', 'attachment_stored_filename'),
    ('bank_transactions', 'matched_payment_order_id'),
    ('assets', 'stable_id'),
    ('quotations', 'quotation_number'),
    ('quotations', 'client_id'),
    ('service_orders', 'quotation_id'),
    ('service_orders', 'commercial_document_id'),
    ('service_orders', 'commercial_document_type'),
    ('quotations', 'gross_total'),
    ('quotations', 'discount_amount'),
    ('quotations', 'final_amount'),
    ('quotations', 'driving_billing_mode'),
    ('quotations', 'settlement_mode'),
    ('contracts', 'driving_billing_mode'),
    ('contracts', 'settlement_mode'),
    ('customer_reimbursements', 'gross_amount'),
    ('customer_reimbursements', 'discount_amount'),
    ('accounts', 'is_contra'),
}
WRITER_LOCK = 733252001
_PROTECTED = re.compile(r"'(?:''|[^'])*'|\"(?:\"\"|[^\"])*\"|--[^\n]*|/\*[\s\S]*?\*/")


def postgres_enabled():
    url = os.environ.get('DATABASE_URL', '')
    if url and not url.startswith(('postgresql://', 'postgres://')):
        raise RuntimeError('DATABASE_URL must be a PostgreSQL URL.')
    if not url:
        raise RuntimeError('DATABASE_URL is required; PostgreSQL is the only supported backend.')
    return True


class DatabaseError(Exception):
    """Base exception exposed by the PostgreSQL application adapter."""


class IntegrityError(DatabaseError):
    """A PostgreSQL constraint rejected a statement."""


class OperationalError(DatabaseError):
    """A PostgreSQL statement or connection operation failed."""


class NotSupportedError(DatabaseError):
    """The application requested SQL outside the reviewed PostgreSQL subset."""


def protect(sql):
    values = []
    def stash(match):
        values.append(match.group())
        return f'__sql_literal_{len(values)-1}__'
    masked = _PROTECTED.sub(stash, sql)
    def restore(text, escape_percent=False):
        return re.sub(r'__sql_literal_(\d+)__', lambda m: values[int(m[1])].replace('%','%%') if escape_percent else values[int(m[1])], text)
    return masked, restore


def translate_sql(sql, bound=False):
    masked, restore = protect(sql.strip().rstrip(';'))
    masked = re.sub(r'\bgroup_concat\s*\(', 'string_agg(', masked, flags=re.I)
    for old,new in [('date','invoice_sqlite_date'),('datetime','invoice_sqlite_datetime'),('julianday','invoice_sqlite_julianday'),('instr','strpos'),('ifnull','coalesce')]:
        masked = re.sub(r'\b'+old+r'\s*\(', new+'(', masked, flags=re.I)
    # SQLite 会话内自增游标：identity 插入在会话内调用 nextval，lastval() 等价。
    masked = re.sub(r'\blast_insert_rowid\s*\(\s*\)', 'lastval()', masked, flags=re.I)
    masked = re.sub(r'\b([a-zA-Z_][\w.]*)\s+collate\s+nocase\b', r'lower(\1)', masked, flags=re.I)
    # C collation gives the ASCII case folding used by default SQLite LIKE.
    masked = re.sub(r'\b(not\s+)?like\b', lambda m: 'COLLATE "C" '+('NOT ' if m[1] else '')+'ILIKE', masked, flags=re.I)
    def glob(m):
        literal = restore(m[1])
        if not re.fullmatch(r"'(?:[A-Z]|\[0-9\])+'", literal):
            raise NotSupportedError('Unreviewed GLOB expression')
        return "~ '^"+literal[1:-1]+"$'"
    masked = re.sub(r'\bglob\s+(__sql_literal_\d+__)', glob, masked, flags=re.I)
    if re.match(r'insert\s+or\s+ignore\b', masked, re.I):
        masked = re.sub(r'insert\s+or\s+ignore', 'insert', masked, count=1, flags=re.I)
        masked += ' ON CONFLICT DO NOTHING'
    if re.match(r'insert\s+or\s+replace\b', masked, re.I):
        m = re.match(r'insert\s+or\s+replace\s+into\s+(\w+)\s*\(([^)]+)\)', masked, re.I)
        keys = {'settings':['key'], 'ai_photo_analysis':['photo_path','photo_hash','analysis_model','analysis_version']}
        if not m or m[1].lower() not in keys:
            raise NotSupportedError('Unreviewed REPLACE target')
        columns = [c.strip() for c in m[2].split(',')]
        target = keys[m[1].lower()]
        if any(not re.fullmatch(r'\w+', c) for c in columns) or not set(target) <= set(columns):
            raise NotSupportedError('Unreviewed REPLACE columns')
        masked = re.sub(r'insert\s+or\s+replace', 'insert', masked, count=1, flags=re.I)
        masked += ' ON CONFLICT ('+','.join(target)+') DO UPDATE SET '+','.join(c+'=excluded.'+c for c in columns if c not in target)
    # psycopg's percent escaping also applies inside literals when params bind.
    if bound:
        masked = masked.replace('%','%%').replace('?', '%s')
    return restore(masked, escape_percent=bound)


class MissingRowColumnError(KeyError, ValueError):
    """按列名取值但行里没有这一列。

    同时继承 KeyError 与 ValueError：
    - KeyError（LookupError）让 Jinja 把模板里对缺失列的访问按 undefined 渲染，
      与 SQLite 测试环境的 sqlite3.Row（缺列抛 IndexError）行为一致——
      v0.1.310 的「生成工单结算草稿」500 就是模板引用了不存在的列，
      SQLite 测试渲染成空串没被发现、PostgreSQL 生产直接 500。
    - ValueError 保持旧的兼容面（历史上有代码按 ValueError 捕获）。
    """


class Row:
    def __init__(self, names, values):
        self._names = names
        self._values = tuple(self.normalize(v) for v in values)
    @staticmethod
    def normalize(value):
        if isinstance(value, (date,datetime)): return value.isoformat()
        if isinstance(value, Decimal): return float(value)
        return value
    def keys(self): return self._names
    def __getitem__(self, key):
        if isinstance(key, (int,slice)): return self._values[key]
        # sqlite3.Row returns the first column when duplicate labels exist.
        try:
            index = self._names.index(key)
        except ValueError:
            raise MissingRowColumnError(key) from None
        return self._values[index]
    def __iter__(self): return iter(self._values)
    def __len__(self): return len(self._values)


class Cursor:
    def __init__(self, cursor, generated=False):
        self._cursor=cursor
        self.lastrowid=None
        self.rowcount=cursor.rowcount
        self.description=cursor.description
        if generated:
            item=cursor.fetchone()
            self.lastrowid=item[0] if item else None
            self.description=None
    def _row(self, item):
        return None if item is None else Row([d.name for d in self.description], item)
    def fetchone(self): return self._row(self._cursor.fetchone())
    def fetchall(self): return [self._row(r) for r in self._cursor.fetchall()]
    def fetchmany(self,size=1): return [self._row(r) for r in self._cursor.fetchmany(size)]
    def __iter__(self):
        while True:
            item=self.fetchone()
            if item is None: break
            yield item


class PostgreSQLConnection:
    dialect='postgresql'
    def __init__(self, url=None):
        import psycopg  # type: ignore[import-not-found]
        self.driver=psycopg
        self.raw=psycopg.connect(url or os.environ['DATABASE_URL'], autocommit=True, cursor_factory=psycopg.ClientCursor,
            connect_timeout=10, application_name='invoice-tool', options='-c timezone=UTC -c lock_timeout=15000 -c statement_timeout=60000')
        self._locked=False
        self.identities={r[0]:r[1] for r in self.raw.execute(
            "select table_name,column_name from information_schema.columns "
            "where table_schema='public' and (is_identity='YES' or column_default like 'nextval(%')"
        )}
    @property
    def in_transaction(self): return self.raw.info.transaction_status != self.driver.pq.TransactionStatus.IDLE
    def begin_write(self):
        if not self.in_transaction: self.raw.execute('BEGIN')
        if not self._locked:
            # Phase 1 preserves SQLite's serialized writes. Lock before number
            # allocation and before DML. Later tuning can narrow lock scope.
            self.raw.execute('select pg_advisory_xact_lock(%s)',(WRITER_LOCK,))
            self._locked=True
    def execute(self, sql, params=None):
        masked,_=protect(sql.strip())
        kind=masked.split(None,1)[0].lower() if masked.strip() else ''
        if re.fullmatch(r'begin(?:\s+immediate)?\s*;?',sql.strip(),re.I):
            self.begin_write()
            return Cursor(self.raw.execute('select 1 where false'))
        if kind=='pragma':
            raise NotSupportedError('PRAGMA is unavailable on PostgreSQL')
        if kind not in {'select','with','insert','update','delete','explain','savepoint','release','rollback'}:
            raise NotSupportedError('Schema changes require the PostgreSQL migration tool')
        writing=kind in {'insert','update','delete'} or (kind=='with' and re.search(r'\b(insert|update|delete)\b',masked,re.I))
        if writing: self.begin_write()
        translated=translate_sql(sql, params is not None)
        generated=False
        match=re.match(r'insert\s+into\s+(\w+)\b',translated,re.I)
        if match and match[1] in self.identities and not re.search(r'\breturning\b',masked,re.I):
            translated += ' RETURNING '+self.identities[match[1]]
            generated=True
        savepoint=self.in_transaction and kind not in {'savepoint','release','rollback'}
        if savepoint: self.raw.execute('SAVEPOINT invoice_statement')
        try:
            cursor=self.raw.execute(translated, params)
            result=Cursor(cursor, generated)
            if savepoint: self.raw.execute('RELEASE SAVEPOINT invoice_statement')
            return result
        except self.driver.Error as error:
            if savepoint:
                self.raw.execute('ROLLBACK TO SAVEPOINT invoice_statement')
                self.raw.execute('RELEASE SAVEPOINT invoice_statement')
            cls=IntegrityError if isinstance(error,self.driver.IntegrityError) else OperationalError
            raise cls(str(error)) from error
    def executemany(self,sql,items):
        result=None
        for params in items: result=self.execute(sql,params)
        return result
    def executescript(self,sql):
        raise NotSupportedError('Run versioned PostgreSQL migrations before application startup')
    def commit(self):
        self.raw.commit()
        self._locked=False
    def rollback(self):
        self.raw.rollback()
        self._locked=False
    def close(self):
        self.raw.close()
    def __enter__(self): return self
    def __exit__(self,exc_type,exc,tb):
        self.rollback() if exc_type else self.commit()


def lock_number_allocation(connection):
    if getattr(connection,'dialect',None)=='postgresql': connection.begin_write()


def verify_postgres_schema():
    c=PostgreSQLConnection()
    try:
        row=c.raw.execute('select version from invoice_schema_version where singleton=1').fetchone()
        if not row or row[0]!=SCHEMA_VERSION:
            raise RuntimeError('PostgreSQL schema version mismatch; run the migration tool first.')
        tables = {
            item[0] for item in c.raw.execute(
                "select table_name from information_schema.tables where table_schema='public'"
            ).fetchall()
        }
        missing_tables = REQUIRED_PRODUCTION_TABLES - tables
        columns = {
            (item[0], item[1]) for item in c.raw.execute(
                "select table_name,column_name from information_schema.columns where table_schema='public'"
            ).fetchall()
        }
        missing_columns = REQUIRED_PRODUCTION_COLUMNS - columns
        if missing_tables or missing_columns:
            missing = sorted(missing_tables) + [f'{table}.{column}' for table,column in sorted(missing_columns)]
            raise RuntimeError('PostgreSQL schema is missing required migrations: ' + ', '.join(missing))
    finally:
        c.close()
