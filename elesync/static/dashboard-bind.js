/* Bind dashboard actions without inline event-handler attributes.
   CSP script-src is 'self' only, so onclick/onchange in markup would be blocked.
   Handlers live in data-on* attributes and this file dispatches a small,
   allowlisted call language — never eval. */
(function () {
  const ATTRS = {
    click: 'data-onclick',
    change: 'data-onchange',
    input: 'data-oninput',
    keydown: 'data-onkeydown',
    dragover: 'data-ondragover',
    dragleave: 'data-ondragleave',
    drop: 'data-ondrop',
    submit: 'data-onsubmit',
  };

  function parseArg(raw, event, el) {
    const value = raw.trim();
    if (value === 'this') return el;
    if (value === 'event') return event;
    if (value === 'this.files') return el.files;
    if (value === 'this.value') return el.value;
    if (value === 'true') return true;
    if (value === 'false') return false;
    if (value === 'null') return null;
    if (/^-?\d+(?:\.\d+)?$/.test(value)) return Number(value);
    const quoted = value.match(/^'([^']*)'$/) || value.match(/^"([^"]*)"$/);
    if (quoted) return quoted[1];
    const field = value.match(/^document\.getElementById\('([^']+)'\)\.value$/);
    if (field) {
      const node = document.getElementById(field[1]);
      return node ? node.value : '';
    }
    throw new Error('unsupported handler argument');
  }

  function splitArgs(src) {
    const args = [];
    let current = '';
    let quote = '';
    for (let i = 0; i < src.length; i += 1) {
      const ch = src[i];
      if (quote) {
        current += ch;
        if (ch === quote) quote = '';
        continue;
      }
      if (ch === "'" || ch === '"') {
        quote = ch;
        current += ch;
        continue;
      }
      if (ch === ',') {
        args.push(current);
        current = '';
        continue;
      }
      current += ch;
    }
    if (current.trim() || args.length) args.push(current);
    return args;
  }

  function runStatement(statement, event, el) {
    const src = statement.trim();
    if (!src) return;
    if (src === 'event.preventDefault()') {
      event.preventDefault();
      return;
    }
    if (src === "this.classList.add('drag-over')") {
      el.classList.add('drag-over');
      return;
    }
    if (src === "this.classList.remove('drag-over')") {
      el.classList.remove('drag-over');
      return;
    }
    if (src === 'this.click()') {
      el.click();
      return;
    }
    const clickFile = src.match(/^document\.getElementById\('([^']+)'\)\.click\(\)$/);
    if (clickFile) {
      const node = document.getElementById(clickFile[1]);
      if (node) node.click();
      return;
    }
    const call = src.match(/^([A-Za-z_][A-Za-z0-9_]*)\((.*)\)$/);
    if (!call) throw new Error('unsupported handler');
    const fn = window[call[1]];
    if (typeof fn !== 'function') return;
    const args = call[2].trim() ? splitArgs(call[2]).map((part) => parseArg(part, event, el)) : [];
    fn.apply(window, args);
  }

  function run(spec, event, el) {
    let source = String(spec || '').trim();
    if (!source) return;
    if (source.startsWith('if(event.target===this)')) {
      if (event.target !== el) return;
      source = source.slice('if(event.target===this)'.length);
    }
    if (source.startsWith("if(event.key==='Enter'||event.key===' '){") && source.endsWith('}')) {
      if (event.key !== 'Enter' && event.key !== ' ') return;
      source = source.slice("if(event.key==='Enter'||event.key===' '){".length, -1);
    }
    source.split(';').forEach((statement) => runStatement(statement, event, el));
  }

  Object.keys(ATTRS).forEach((eventName) => {
    const attr = ATTRS[eventName];
    document.addEventListener(
      eventName,
      (event) => {
        const target = event.target;
        if (!(target instanceof Element)) return;
        const el = target.closest('[' + attr + ']');
        if (!el) return;
        run(el.getAttribute(attr), event, el);
      },
      true
    );
  });
})();
