/* Tabulator 6.3.1. The original table remains the form/action model so existing
 * validation, attachment handlers and POST payloads do not depend on rendering. */
(() => {
  'use strict';
  const instances = new Map();
  const text = node => (node?.textContent || '').trim();
  const t = value => window.uiTranslate ? window.uiTranslate(value) : value;
  const monetary = /^(金额|明细金额|合同金额|税额|合计|总额|报销金额|报销总额|工时费|差旅费|里程费|基本工资|标准工资|交通工资|加班工资|假期工资|自驾车补|随行车补|随行补贴|租车驾驶补贴|补贴|餐补|报告撰写费|合计工资|住宿费|机票费|行李费|租车费|燃油费|加油费|停车费|打车费|出租车费|住宿|机票|行李|租车|燃油|加油|停车|打车|出租车|其他|收入|成本|毛利润|利润|客户单价|员工\/实际成本单价|Amount|Tax|Line Total)$/;
  // 可分组维度：一级 / 二级分组下拉只列出命中这里的列。「类型」是明细账最常用的分组维度，
  // 原先漏了它 —— 员工往来账这类表就没法按「工资 / 员工报销」分组。
  const dimension = /姓名|工单|站点|客户|员工|人员|施工员|创建人|提交人|开票人|项目|类别|类型|日期|时间|状态|国家|业主|报销编号|发票编号|Description/;
  const valueOf = cell => {
    const control = cell?.querySelector('input:not([type=hidden]),select,textarea');
    return control ? (control.tagName === 'SELECT' ? text(control.selectedOptions[0]) : control.value) : text(cell);
  };
  function amounts(value, currency) {
    const result = {};
    const pattern = /(?:\b(USD|EUR|GBP|CAD|CNY)\s*|([$€£¥])\s*)?(-?\d[\d,]*(?:\.\d+)?)/g;
    const matches = [...String(value).matchAll(pattern)];
    // Ignore compound descriptions; a financial cell must contain one amount.
    if (matches.length !== 1) return result;
    const match = matches[0];
    const unit = currency || match[1] || ({'$':'USD','€':'EUR','£':'GBP','¥':'CNY'}[match[2]]) || 'USD';
    result[unit] = Math.round(Number(match[3].replaceAll(',', '')) * 100);
    return result;
  }
  function total(values) {
    const sums = {};
    values.forEach(value => Object.entries(value || {}).forEach(([currency, cents]) => { sums[currency] = (sums[currency] || 0) + cents; }));
    // 合计行金额与数据单元格保持一致：显示货币符号（$）而不是 ISO 代码（USD）。
    const symbols = {'USD':'$','EUR':'€','GBP':'£','CAD':'C$','CNY':'¥'};
    return Object.entries(sums).map(([currency, cents]) => `${symbols[currency] || (currency + ' ')}${(cents / 100).toLocaleString('en-US', {minimumFractionDigits:2, maximumFractionDigits:2})}`).join('\n');
  }
  function formatQuantity(sum, unit) {
    const value = Math.round((Number(sum) || 0) * 1000) / 1000;
    const text = Object.is(value, -0) ? '0' : String(value);
    return unit ? `${text} ${unit}` : text;
  }
  function button(label, action) {
    const node = document.createElement('button'); node.type = 'button'; node.textContent = t(label);
    node.addEventListener('click', action); return node;
  }
  class Grid {
    constructor(source) {
      this.source = source; this.rows = new Map(); this.nextId = 0; this.ready = false;
      this.listeners=new AbortController();
      const headCells = [...source.tHead.rows[0].cells];
      this.labels = headCells.map(cell => (cell.dataset.gridLabel || text(cell)).replace(/（.*）$/, ''));
      this.headers = this.labels.map(t);
      // 金额列判定：默认按列名白名单（monetary）。列名不在名单里的（如「应付 / 实付 /
      // 抵扣」）由源表 <th data-grid-money> 显式声明 —— 没有金额列就没有小计 / 合计行，
      // 也就没有一级 / 二级分组入口（分组按金额小计才有意义，见 controls()）。
      this.money = this.labels.map((label, index) => !location.pathname.includes('employee-grades')
        && (monetary.test(label) || headCells[index].hasAttribute('data-grid-money')));
      // 数量列（如计费里程）：<th data-grid-number data-grid-unit="英里">。合计显示「2902.9 英里」，不是金额。
      this.quantity = headCells.map(cell => cell.hasAttribute('data-grid-number'));
      this.quantityUnit = headCells.map(cell => (cell.dataset.gridUnit || '').trim());
      // 金额列或数量列里显式声明 <th data-grid-no-calc> 的不参与合计 / 分组小计 / 导出合计
      //（如单价、费率：求和无意义）。金额列仍右对齐 / 数字排序。
      this.calcs = headCells.map((cell, index) => !cell.hasAttribute('data-grid-no-calc') && (this.money[index] || this.quantity[index]));
      this.editable = !!source.querySelector('input:not([type=checkbox]):not([type=hidden]),textarea,select');
      this.key = `grid:${document.body.dataset.gridUser || ''}:${location.pathname}:${source.id || [...document.querySelectorAll('table')].indexOf(source)}`;
      this.shell = document.createElement('section'); this.shell.className = 'system-grid grid-building';
      if(source.classList.contains('photo-query-table'))this.shell.classList.add('photo-ledger-grid');
      if(source.classList.contains('ledger-table'))this.shell.classList.add('field-ledger-grid');
      this.tools = document.createElement('div'); this.tools.className = 'grid-tools no-print';
      this.host = document.createElement('div'); this.shell.append(this.tools, this.host); source.before(this.shell);
      // 骨架屏 overlay：覆盖整个 shell，tableBuilt 后移除。大数据量时给用户明确的加载预期。
      this.loadingOverlay = document.createElement('div');
      this.loadingOverlay.className = 'grid-loading-overlay';
      this.loadingOverlay.innerHTML = '<div class="grid-skeleton-header"></div>' + Array(12).fill('<div class="grid-skeleton-row"></div>').join('');
      this.shell.appendChild(this.loadingOverlay);
      if(source.classList.contains('service-orders-table')) this.shell.classList.add('service-orders-grid');
      this.data = this.read();
      const fitColumns = source.hasAttribute('data-grid-fit-columns');
      const columns = this.headers.map((title, index) => {
        // 列宽提示：源表 <th data-grid-width="440"> 直传给 Tabulator。
        // 镜像出来的列宽跟源表 CSS 里那些 nth-child 规则一点关系都没有，只能这样传。
        // 不传的话 fitDataStretch 会把各列摊成差不多宽：像「员工出发地」这种长文本列
        // 被压到只剩几十像素，「里程 / 交通时长」这种短数字列反倒各占 200px。
        // 注意别指望 widthGrow——fitDataStretch 的实现根本不看它，它只把剩余空间整块
        // 丢给最后一列（想让某列保持声明宽度，就用下面的 data-grid-filler 造一条空列垫底）。
        const headCell = source.tHead.rows[0].cells[index] || {};
        const fixedWidth = parseInt(headCell.dataset ? (headCell.dataset.gridWidth || '') : '', 10);
        return {
          title, field:`c${index}`,
          minWidth: fitColumns ? (Number(headCell.dataset.gridMinWidth) || 36) : 85,
          width: fixedWidth || (!fitColumns && /备注|说明|附件|工作内容/.test(title) ? 240 : undefined),
          ...(fitColumns ? {widthGrow: Number(headCell.dataset.gridWidthGrow) || 1, widthShrink: 1} : {}),
          headerSort: true, variableHeight:true,
          headerTooltip: headCell.getAttribute ? (headCell.getAttribute('title') || false) : false,
          sorter: (a,b) => (this.money[index] || this.quantity[index]) ? this.numeric(a)-this.numeric(b) : String(a).localeCompare(String(b), undefined, {numeric:true}),
          hozAlign: (this.money[index] || this.quantity[index]) ? 'right' : 'left',
          formatter: cell => this.mirror(this.rows.get(cell.getData()._id)?.cells[index], cell),
          ...(this.calcs[index] ? {bottomCalc:(values, data) => this.calcText(index, data), bottomCalcFormatter:'textarea'} : {}),
        };
      });
      if (this.calcs.some(Boolean) && !this.calcs[0]) columns[0].bottomCalc = () => t('小计 / 合计');
      const groupedColumns = [];
      columns.forEach((column, index) => {
        const group = source.tHead.rows[0].cells[index].dataset.columnGroup;
        if (!group) { groupedColumns.push(column); return; }
        const previous = groupedColumns.at(-1);
        if (previous?._group === group) previous.columns.push(column);
        else groupedColumns.push({_group:group, title:t(group), columns:[column]});
      });
      groupedColumns.forEach(column => delete column._group);
      // Opt-in 末尾填充列：源表上写 data-grid-filler。
      // fitDataStretch 的分配规则是「各列按声明宽度排好，剩余空间整块给最后一列」，
      // 所以只要让最后一列是个空列，前面每一列就能精确保持 data-grid-width 声明的宽度，
      // 而不会被剩余空间撑开（宽屏下「员工出发地」会被撑到 1000px 以上）。
      // 必须等分组跑完再追加：分组循环按下标取源表 tHead 的单元格，填充列在源表里没有
      // 对应的 <th>，提前 push 会让 cells[index] 取到 undefined 而整张网格初始化失败。
      if (source.dataset.gridFiller) {
        groupedColumns.push({
          title:'', field:'__filler', widthGrow:1, minWidth:0, headerSort:false, editable:false,
          formatter: () => '',
        });
      }
      // Opt-in frozen header / fixed body height. Set `data-grid-height="100%"`
      // (or any CSS height) on the source table; without it the grid keeps the
      // legacy behaviour of growing with the page.
      const mobileFlow = window.matchMedia('(max-width: 1024px)').matches
        && !source.closest('.permission-app');
      const gridHeight = mobileFlow ? undefined : source.dataset.gridHeight;
      // Opt-in totals-row position: data-grid-calcs="bottom" keeps the yellow
      // totals row in the footer only (dense ERP look); default stays "both".
      const gridCalcs = source.dataset.gridCalcs;
      this.grid = new Tabulator(this.host, {
        data:this.data, index:'_id', columns:groupedColumns, columnHeaderVertAlign:'middle', layout:fitColumns ? 'fitColumns' : 'fitDataStretch', renderVertical:'basic',
        ...(gridHeight ? {height:gridHeight, columnHeaderVertAlign:'middle'} : {}),
        movableColumns:true, columnCalcs: gridCalcs === 'bottom' ? 'bottom' : 'both', groupClosedShowCalcs:true,
        groupToggleElement:'header', placeholder:t('没有符合条件的记录'),
        groupHeader:(value,count,data,group) => {
          const label=button(`${value || '—'} · ${count}`,event => { event.stopPropagation(); group.toggle(); });
          label.className='grid-group-toggle';
          label.setAttribute('aria-expanded',String(group.isVisible()));
          return label;
        },
        rowFormatter: row => {
          const data = row.getData();
          const element = row.getElement();
          element.classList.toggle('is-selected', this.rows.get(data._id)?.classList.contains('is-selected'));
          // 行底色 class（open-invoiced / closed-invoiced / closed-paid）直接从数据读，
          // 不依赖 sourceRow DOM 元素查找——read() 重建 Map 后索引错位会导致丢 class。
          ['closed-paid','closed-invoiced','open-invoiced'].forEach(className => element.classList.toggle(className, (data._rowClass || '').includes(className)));
        },
      });
      this.grid.on('tableBuilt', () => { this.ready=true; source.classList.add('grid-source'); this.controls(); this.sync(); this.shell.classList.remove('grid-building'); this.loadingOverlay?.remove(); settle(); });
      this.grid.on('renderComplete', () => { this.scheduleParentTotals(); this.updateCount(); });
      this.grid.on('dataFiltered', () => this.updateCount());
      this.grid.on('dataProcessed', () => this.updateCount());
      this.grid.on('columnResized', () => this.parentTotals());
      this.grid.on('groupVisibilityChanged', (group,visible) => {
        group.getElement()?.querySelector?.('.grid-group-toggle')?.setAttribute('aria-expanded',String(visible));
        this.parentTotals();
      });
      this.grid.on('columnVisibilityChanged', () => this.parentTotals());
      this.grid.on('rowClick', (event,row) => {
        if (event.target.closest('a,button,input,select,textarea,label')) return;
        this.rows.get(row.getData()._id)?.click();
      });
      this.observer = new MutationObserver(records => {
        // Row selection only changes a CSS class and its accessibility state. Replacing all Tabulator data
        // for that visual-only change resets the grid's vertical scroll and
        // makes selecting an employee look like a page refresh.
        const selectionOnly = records.length && records.every(record =>
          record.type === 'attributes' &&
          ['class', 'aria-selected'].includes(record.attributeName) &&
          record.target.matches('tbody tr[data-row-id]')
        );
        if (selectionOnly) {
          this.grid.getRows().forEach(row => {
            const sourceRow = this.rows.get(row.getData()._id);
            row.getElement().classList.toggle(
              'is-selected',
              !!sourceRow?.classList.contains('is-selected')
            );
          });
          return;
        }
        // 单元格内的「操作控件」自我替换（如报销详情页点「智能解读」后按钮变成
        // 「解读结果」链接）同样只改呈现、不动数据。走 replaceData 会重建整张表、
        // 把表格内部滚动位置清零 —— 用户看到的就是「点一下页面就往上跳」。
        // 只重绘受影响的单元格即可。
        const controlsOnly = records.length && records.every(record =>
          record.type === 'childList' &&
          record.target.closest?.('[data-interpret-cell]')
        );
        if (controlsOnly) {
          const cells = new Set();
          records.forEach(record => {
            const cell = record.target.closest?.('td');
            if (cell) cells.add(cell);
          });
          cells.forEach(sourceCell => {
            const row = sourceCell.closest('tr');
            const tRow = this.grid.getRow(row?._gridId);
            // reformat 会重跑 formatter → mirror()，把最新 DOM 镜像进这一行。
            tRow?.reformat();
          });
          return;
        }
        this.schedule();
      });
      this.observer.observe(source, {subtree:true, childList:true, characterData:true, attributes:true});
      source.addEventListener('input', () => this.schedule());
      source.addEventListener('change', () => this.schedule());
      source.addEventListener('invalid', event => {
        event.preventDefault();
        if(this.validationPending) return;
        this.validationPending=true;
        const row=this.grid.getRow(event.target.closest('tr')._gridId);
        const column=this.grid.getColumn(`c${event.target.closest('td').cellIndex}`);column?.show();
        let group=row?.getGroup();while(group){group.show();group=group.getParentGroup();}
        setTimeout(()=>{
          this.validationPending=false;
          const mirror = [...this.host.querySelectorAll('input,select,textarea')].find(node => node._source === event.target);
          if (mirror) { mirror.focus(); mirror.setCustomValidity(event.target.validationMessage); mirror.reportValidity(); }
        },0);
      }, true);
      source.closest('form')?.addEventListener('reset',()=>setTimeout(()=>this.schedule(),0),{signal:this.listeners.signal});
      // 只在宽度真正变化时才 redraw：高度抖动（如合计行重建）引发的
      // ResizeObserver 回调若也触发 redraw，会形成自我反馈循环，
      // 表现就是底部「小计 / 合计」黄色行不停闪烁。
      this.lastGridWidth = undefined;
      this.redrawTimes = [];
      this.resizeObserver=new ResizeObserver(entries => {
        if(!this.ready || !this.host.offsetWidth) return;
        const width = entries[entries.length-1].contentRect.width;
        if(this.lastGridWidth === undefined){ this.lastGridWidth = width; return; }
        if(Math.abs(width - this.lastGridWidth) < 1) return;
        const now = performance.now();
        this.redrawTimes = this.redrawTimes.filter(time => now - time < 4000);
        // 熔断：4 秒内超过 8 次 redraw 视为尺寸振荡循环，暂停响应直至窗口期滑出。
        if(this.redrawTimes.length >= 8) return;
        this.redrawTimes.push(now);
        this.lastGridWidth = width;
        this.grid.redraw();
      });this.resizeObserver.observe(this.shell);
    }
    numeric(value) { return Number(String(value).replace(/[^\d.-]/g,'')) || 0; }
    calcText(index, data) {
      if (this.quantity[index]) {
        const sum = (data || []).reduce((total, row) => total + (Number(row[`q${index}`]) || 0), 0);
        return formatQuantity(sum, this.quantityUnit[index]);
      }
      return total((data || []).map(row => row[`m${index}`]));
    }
    parentTotals() {
      if(!this.ready) return;
      this.host.querySelectorAll('.grid-parent-calc').forEach(node=>node.remove());
      const levels=new Map();const parents=[];
      const walk=(groups,depth)=>groups.forEach(group=>{levels.set(group.getElement(),depth);const children=group.getSubGroups();if(children.length){walk(children,depth+1);parents.push(group);}});
      walk(this.grid.getGroups(),0);
      const gather=group=>group.getSubGroups().length ? group.getSubGroups().flatMap(gather) : group.getRows().map(row=>row.getData());
      for(const group of parents){
        const header=group.getElement();if(!header?.parentElement)continue;
        const data=gather(group);const summary=document.createElement('div');summary.className='tabulator-row tabulator-calcs grid-parent-calc';summary.setAttribute('role','row');
        let labeled=false;
        this.leafColumns().filter(column=>column.isVisible()).forEach(column=>{
          const cell=document.createElement('div');cell.className='tabulator-cell';cell.setAttribute('role','cell');cell.style.width=`${column.getWidth()}px`;cell.style.whiteSpace='pre-wrap';
          const index=Number(column.getField().slice(1));
          if(this.calcs[index]){cell.textContent=this.calcText(index, data);cell.style.textAlign='right';}
          else if(!labeled){cell.textContent=`${group.getKey()} · ${t('小计')}`;labeled=true;}
          summary.append(cell);
        });
        let next=header.nextElementSibling;
        while(next && !(levels.has(next) && levels.get(next)<=levels.get(header)))next=next.nextElementSibling;
        header.parentElement.insertBefore(summary,next);
      }
    }
    read() {
      this.rows.clear();
      return [...this.source.tBodies].flatMap(body => [...body.rows]).filter(row => !row.querySelector('td.empty') && !row.matches('.report-total,.table-summary-row') && !row.hidden && row.style.display !== 'none').map(row => {
        if(!row._gridId) row._gridId = ++this.nextId;
        this.rows.set(row._gridId,row);
        const data = {_id:row._gridId, _rowClass: row.className};
        this.headers.forEach((_,index) => {
          data[`c${index}`]=valueOf(row.cells[index]);
          // 结算单金额单元格的 input.value 已是「实际生效金额」（来源 + 人工调整），
          // 不能再叠加 data-auto-amount，否则会重复计数。
          if (this.quantity[index]) data[`q${index}`] = this.numeric(data[`c${index}`]);
          else data[`m${index}`]=amounts(data[`c${index}`],row.cells[index]?.dataset.gridCurrency || row.dataset.currency);
        });
        return data;
      });
    }
    mirror(source, cell) {
      const wrapper = document.createElement('div'); wrapper.className='grid-cell-content translatable-text';
      if (!source) return wrapper;
      wrapper.innerHTML = source.innerHTML;
      // v0.1.387: translate dynamically mirrored content (i18n pass ran before this mirror existed)
      if (window.uiTranslate) {
        // 只翻译 UI 字面量上下文（标签/按钮/状态徽章/提示等）。数据值——
        // 客户简称、人名、公司名、站点名、编码、日期、金额等——必须原样显示，
        // 绝不能过 uiTranslate（否则 "同飞" 会被误翻成 "same 飞"）。
        const uiLiteral = "label, button, option, summary, th, legend, small, .eyebrow, .muted-line, .empty, .field-error, .status, .flash, .map-summary, .map-attribution-note, .erp-badge, .erp-summary-item, .erp-status";
        const walker = document.createTreeWalker(wrapper, NodeFilter.SHOW_TEXT, null);
        let textNode;
        while ((textNode = walker.nextNode())) {
          if (textNode.textContent && /[\u4e00-\u9fff]/.test(textNode.textContent)) {
            if (textNode.parentElement?.closest(uiLiteral)) {
              textNode.textContent = window.uiTranslate(textNode.textContent, true);
            }
          }
        }
      }
      const originals = [...source.querySelectorAll('*')];
      [...wrapper.querySelectorAll('*')].forEach((copy,index) => {
        const original=originals[index]; copy.removeAttribute('id'); copy.removeAttribute('name'); copy.removeAttribute('form');
        [...copy.attributes].filter(attr => attr.name.startsWith('on')).forEach(attr => copy.removeAttribute(attr.name));
        if (copy.matches('input,select,textarea')) {
          copy._source=original; copy.removeAttribute('required');
          if(copy.type !== 'file') copy.value=original.value;
          else copy.files=original.files;
          if('checked' in copy) copy.checked=original.checked;
          for(const eventName of ['input','change']) copy.addEventListener(eventName,event => {
            event.stopPropagation(); copy.setCustomValidity('');
            if(copy.type==='file') original.files=copy.files;
            else original.value=copy.value;
            if('checked' in copy) original.checked=copy.checked;
            original.dispatchEvent(new Event(eventName,{bubbles:true}));
          });
        } else if (copy.matches('button,a,[onclick],[data-image-preview]') || original.hasAttribute('onclick')) {
          copy.addEventListener('click',event => { event.preventDefault(); event.stopPropagation();
            if (original.matches('.expense-source-icon')) {
              original.dispatchEvent(new CustomEvent('expense-source-open', {detail: {anchor: copy}}));
            } else original.click(); });
        }
      });
      wrapper.addEventListener('focusout', () => setTimeout(() => this.schedule(),0));
      return wrapper;
    }
    schedule() { clearTimeout(this.timer); this.timer=setTimeout(() => this.sync(),60); }
    scheduleParentTotals() {
      // renderComplete 在一次 replaceData 里可能连发多次，
      // parentTotals 的增删节点又会改变表格高度；合并到下一帧只跑一次。
      if(this.parentTotalsScheduled) return;
      this.parentTotalsScheduled = true;
      requestAnimationFrame(() => { this.parentTotalsScheduled = false; if(this.ready) this.parentTotals(); });
    }
    sync() {
      if(!this.ready) return;
      // Do not reconstruct an active editor (including file pickers) while typing.
      if(this.host.contains(document.activeElement) && document.activeElement.matches('input:not([type=file]):not([type=checkbox]),textarea')) return;
      const data=this.read();
      const signature=JSON.stringify(data)+this.source.innerHTML+JSON.stringify([...this.source.querySelectorAll('input,select,textarea')].map(input=>[input.value,input.checked,input.disabled]));
      if(signature===this.signature) return;
      // 只有 checkbox 勾选状态变了（如消息页批量选择、报销候选池多选）时，
      // 不能走 replaceData：那会重建整张表，把纵向滚动清零、并丢掉刚勾好的
      // 选中态 —— 用户看到的就是「勾一个，列表跳回顶部」。行数据本身没变，
      // 只需把原表的 checkbox 状态同步给镜像出来的那些副本。
      // 判据 = 行数据 / 文本没变，且勾选态**确实变了**（全都一样的话签名也不会变，
      // 走不到这里；所以这里要求「有差异」而不是「全相同」）。
      const boxStates = [...this.source.querySelectorAll('input[type=checkbox]')].map(box=>box.checked);
      const previous = this.boxSnapshot;
      const hasBoxSnapshot = Array.isArray(previous) && previous.length === boxStates.length;
      const boxesChanged = hasBoxSnapshot && previous.some((value, index) => value !== boxStates[index]);
      const onlyCheckboxes = boxStates.length > 0 && boxesChanged &&
        this.textSnapshot === this.source.innerHTML &&
        JSON.stringify(this.dataSnapshot) === JSON.stringify(data);
      if (onlyCheckboxes) {
        this.signature = signature;
        this.boxSnapshot = boxStates;
        this.grid.getRows().forEach(row=>{
          const sourceBox = this.rows.get(row.getData()._id)?.querySelector('input[type=checkbox]');
          const mirrorBox = row.getElement()?.querySelector('input[type=checkbox]');
          if (sourceBox && mirrorBox) mirrorBox.checked = sourceBox.checked;
        });
        return;
      }
      const now = performance.now();
      this.syncTimes = (this.syncTimes || []).filter(time => now - time < 4000);
      // 熔断：4 秒内超过 12 次 replaceData 视为病态变更循环（例如浏览器
      // 翻译插件反复改写表格文本），跳过本次刷新避免底部合计行持续闪烁。
      if(this.syncTimes.length >= 12) return;
      this.syncTimes.push(now); this.signature=signature;
      this.boxSnapshot = boxStates;
      this.textSnapshot = this.source.innerHTML;
      this.dataSnapshot = JSON.parse(JSON.stringify(data));
      this.grid.replaceData(data).then(()=>this.updateCount());
    }
    updateCount() {
      if(!this.count) return;
      const all=this.grid.getDataCount(); const active=this.grid.getDataCount('active');
      this.count.textContent=`${active===all ? all : `${active} / ${all}`} ${t('条记录')}`;
    }
    leafColumns() {
      const flatten = columns => columns.flatMap(column => column.getSubColumns().length ? flatten(column.getSubColumns()) : [column]);
      return flatten(this.grid.getColumns());
    }
    controls() {
      this.count=document.createElement('span'); this.count.className='grid-count'; this.tools.append(this.count);
      if(!this.editable) {
        const search=document.createElement('input'); search.type='search'; search.placeholder=t('表内搜索'); search.setAttribute('aria-label',t('表内搜索'));
        search.addEventListener('input',() => this.grid.setFilter(row => this.headers.some((_,index) => String(row[`c${index}`]).toLocaleLowerCase().includes(search.value.toLocaleLowerCase()))));
        this.tools.append(search);
      }
      if(this.money.some(Boolean)) {
        const selects=[0,1].map(level => {
          const select=document.createElement('select'); select.setAttribute('aria-label',t(level ? '二级分组' : '一级分组'));
          select.add(new Option(t(level ? '二级分组：无' : '分组：无'),''));
          this.headers.forEach((label,index) => { if(!this.money[index] && dimension.test(this.labels[index])) select.add(new Option(label,`c${index}`)); });
          this.tools.append(select); return select;
        });
        selects.forEach(select => select.addEventListener('change',() => { const fields=[...new Set(selects.map(item=>item.value).filter(Boolean))]; this.groupFields=fields; this.grid.setGroupBy(fields.length ? fields : false); }));
        const toggle = open => { const visit=groups=>groups.forEach(group=>{open?group.show():group.hide();visit(group.getSubGroups());});visit(this.grid.getGroups()); };
        this.tools.append(button('展开',()=>toggle(true)),button('折叠',()=>toggle(false)));
      }
      const settings=document.createElement('details'); settings.className='grid-columns';
      const summary=document.createElement('summary'); summary.textContent=t('列设置');settings.append(summary);
      const menu=document.createElement('div');
      this.leafColumns().forEach(column=>{const label=document.createElement('label');const check=document.createElement('input');check.type='checkbox';check.checked=true;check.addEventListener('change',()=>check.checked?column.show():column.hide());label.append(check,document.createTextNode(column.getDefinition().title));menu.append(label);});
      menu.append(button('恢复默认',()=>{this.leafColumns().forEach(column=>column.show());menu.querySelectorAll('input').forEach(input=>input.checked=true);}));settings.append(menu);this.tools.append(settings);
      document.addEventListener('click',event=>{if(!settings.contains(event.target))settings.open=false;},{signal:this.listeners.signal});
      settings.addEventListener('focusout',()=>setTimeout(()=>{if(!settings.contains(document.activeElement))settings.open=false;},0));
    }
    export() {
      const columns=this.leafColumns().filter(column=>column.isVisible() && !/^(操作|选择)$/.test(column.getDefinition().title));
      const active=this.grid.getData('active');
      const fields=this.groupFields || [];
      const summary=(data,label)=>columns.map((column,index)=>{
        const field=column.getField();const number=Number(field.slice(1));
        return this.calcs[number] ? this.calcText(number, data) : index===0 ? label : '';
      });
      const collect=(data,level)=>{
        if(level>=fields.length) return data.map(row=>columns.map(column=>row[column.getField()]));
        const groups=new Map();data.forEach(row=>{const key=row[fields[level]];if(!groups.has(key))groups.set(key,[]);groups.get(key).push(row);});
        return [...groups].flatMap(([key,rows])=>[...collect(rows,level+1),summary(rows,`${key} · ${t('小计')}`)]);
      };
      const rows=collect(active,0);
      if(this.calcs.some(Boolean))rows.push(summary(active,t('合计')));
      return {headers:columns.map(column=>column.getDefinition().title),rows};
    }
  }
  function settle() {
    if([...instances.values()].every(instance=>instance.ready)) document.documentElement.classList.remove('grids-pending');
  }
  function scan() {
    if(!window.Tabulator || location.pathname.includes('/print')) { document.documentElement.classList.remove('grids-pending'); return; }
    for(const [source,instance] of instances)if(!source.isConnected){clearTimeout(instance.timer);instance.listeners.abort();instance.observer.disconnect();instance.resizeObserver.disconnect();instance.grid.destroy();instance.shell.remove();instances.delete(source);}
    document.querySelectorAll('table').forEach(source=>{
      if(instances.has(source) || source.hasAttribute('data-no-system-grid') || source.closest('.system-grid') || !source.tHead?.rows[0]?.cells.length) return;
      try { const instance=new Grid(source); instances.set(source,instance); } catch(error) { source.dataset.gridFailed='true'; source.previousElementSibling?.classList.contains('grid-building') && source.previousElementSibling.remove(); console.error('Grid initialization failed',error); }
    });
    settle();
  }
  window.systemGrids={instances,scan,payload:source=>instances.get(source)?.export()};
  document.addEventListener('DOMContentLoaded',()=>{
    scan();
    let timer; new MutationObserver(records=>{
      if(records.some(record=>record.target.nodeName==='THEAD' || [...record.addedNodes,...record.removedNodes].some(node=>node.nodeType===1 && (node.matches('table,thead') || node.querySelector('table'))))) {clearTimeout(timer);timer=setTimeout(scan,0);}
    }).observe(document.body,{childList:true,subtree:true});
  });
})();
