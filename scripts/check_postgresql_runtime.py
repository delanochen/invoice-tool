"""Read-only verification of a running invoice PostgreSQL configuration.

Failures print the underlying error class and a redacted message. Connection
URLs, userinfo, and password assignments are removed before anything is logged.
"""
import argparse
import json
import re
import subprocess
import sys


_POSTGRES_URL_RE = re.compile(r'(?i)\bpostgres(?:ql)?://[^\s\'"]+')
_USERINFO_RE = re.compile(r'//[^/\s:@]+:[^/\s@]+@')
_SECRET_RE = re.compile(
    r'(?i)(password|passwd|pwd|secret|token|dsn)(\s*[=:]\s*)(\S+)'
)


def redact_text(text):
    value = '' if text is None else str(text)
    value = _POSTGRES_URL_RE.sub('postgresql://[redacted]', value)
    value = _USERINFO_RE.sub('//[redacted]@', value)
    value = _SECRET_RE.sub(r'\1\2[redacted]', value)
    return value


def failure_detail(stdout, stderr):
    """Return `Class: message` from checker output, without a DSN or password."""
    for source in (stdout, stderr):
        for line in reversed((source or '').splitlines()):
            candidate = line.strip()
            if not candidate:
                continue
            try:
                payload = json.loads(candidate)
            except json.JSONDecodeError:
                continue
            if isinstance(payload, dict) and ('error' in payload or 'error_class' in payload):
                kind = redact_text(payload.get('error_class') or 'Error')
                message = redact_text(payload.get('error') or '')
                return f'{kind}: {message}'[:500]
    fallback_source = (stderr or stdout or '').strip()
    if not fallback_source:
        return 'verify endpoint, role, schema and grants'
    fallback = redact_text(fallback_source.splitlines()[-1].strip())
    return (fallback or 'verify endpoint, role, schema and grants')[:500]


CHECK = r'''
import json, os, re, sys
from urllib.parse import urlsplit
import psycopg
from database import SCHEMA_VERSION

def redact(text):
    text = '' if text is None else str(text)
    text = re.sub(r'(?i)postgres(?:ql)?://[^\s\'"]+', 'postgresql://[redacted]', text)
    text = re.sub(r'//[^/\s:@]+:[^/\s@]+@', '//[redacted]@', text)
    text = re.sub(r'(?i)(password|passwd|pwd|secret|token|dsn)(\s*[=:]\s*)(\S+)', r'\1\2[redacted]', text)
    return text

def emit_failure(error_class, message):
    sys.stdout.write(json.dumps({
        'ok': False,
        'error_class': str(error_class),
        'error': redact(message),
    }) + '\n')
    raise SystemExit(1)

try:
    expected, host = sys.argv[1:]
    url = os.environ.get('DATABASE_URL', '')
    parts = urlsplit(url)
    if parts.scheme not in ('postgresql', 'postgres') or parts.hostname != host:
        emit_failure('RuntimeCheckError', 'Unexpected PostgreSQL endpoint')
    if parts.path != '/' + expected or parts.username != 'invoice_app':
        emit_failure('RuntimeCheckError', 'Unexpected PostgreSQL database or runtime role')
    with psycopg.connect(url, connect_timeout=10, options='-c default_transaction_read_only=on -c statement_timeout=10000') as c:
        name, role = c.execute('select current_database(), current_user').fetchone()
        if (name, role) != (expected, 'invoice_app'):
            emit_failure('RuntimeCheckError', 'Runtime database identity mismatch')
        if c.execute('select rolsuper or rolcreatedb or rolcreaterole from pg_roles where rolname=current_user').fetchone()[0]:
            emit_failure('RuntimeCheckError', 'Runtime role has excessive privileges')
        if c.execute("select has_schema_privilege(current_user,'public','CREATE')").fetchone()[0]:
            emit_failure('RuntimeCheckError', 'Runtime role may create schema objects')
        version = c.execute('select version from invoice_schema_version where singleton=1').fetchone()
        if not version or version[0] != SCHEMA_VERSION:
            emit_failure('RuntimeCheckError', 'Schema version mismatch')
        for table in ('invoice_schema_version', 'invoice_sqlite_columns', 'data_repair_archive'):
            if c.execute("select has_table_privilege(current_user,%s,'INSERT,UPDATE,DELETE')", (table,)).fetchone()[0]:
                emit_failure('RuntimeCheckError', 'Protected table is writable by runtime role')
        if c.execute("select count(*) from pg_constraint where connamespace='public'::regnamespace and contype='f' and not convalidated").fetchone()[0]:
            emit_failure('RuntimeCheckError', 'Unvalidated foreign keys')
    print(json.dumps({'database': name, 'role': role, 'schema': version[0], 'read_only_check': 'passed'}))
except SystemExit:
    raise
except Exception as exc:
    emit_failure(type(exc).__name__, exc)
'''


def check(container, database, host):
    if container not in ('invoice-tool', 'invoice-pg-browser'):
        raise ValueError('Unexpected application container')
    result = subprocess.run(
        ['docker', 'exec', container, 'python', '-c', CHECK, database, host],
        capture_output=True, text=True,
    )
    if result.returncode:
        detail = failure_detail(result.stdout, result.stderr)
        message = f'PostgreSQL runtime check failed: {detail}'
        print(message, file=sys.stderr)
        raise RuntimeError(message)
    try:
        payload = json.loads(result.stdout)
    except json.JSONDecodeError:
        message = 'PostgreSQL runtime check failed: invalid checker output'
        print(message, file=sys.stderr)
        raise RuntimeError(message) from None
    if isinstance(payload, dict) and payload.get('ok') is False:
        detail = failure_detail(result.stdout, result.stderr)
        message = f'PostgreSQL runtime check failed: {detail}'
        print(message, file=sys.stderr)
        raise RuntimeError(message)
    return payload


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--container', default='invoice-tool')
    parser.add_argument('--database', required=True)
    parser.add_argument('--host', default='postgres')
    args = parser.parse_args()
    print(json.dumps(check(args.container, args.database, args.host)))
