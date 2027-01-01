"""Web driver: Playwright (Chromium).

The page is read as structure, not pixels: every visible interactive element is
listed with its role and accessible name, and tagged in the page so an action
can address exactly that element.
"""

from __future__ import annotations

import hashlib
import re
import shutil
import time
from collections.abc import Mapping
from dataclasses import replace
from pathlib import Path
from types import MappingProxyType
from typing import Any
from urllib.parse import urlsplit

from ..errors import ActionError, EnvError
from ..models import Action, Observation, UiElement

_ATTR = "data-parity-id"
_MAX_ELEMENTS = 250
_ACTION_TIMEOUT_MS = 5000

_OVERLAY_ID = "parity-overlay"
_SHOW_PAUSE_MS = 900  # a visible browser holds each outline this long, so a person can follow

# Draws an outline around the element about to be used, and a caption saying what happens.
# aria-hidden and pointer-events:none: the agent never reads it and clicks pass through it.
# It is removed before the next screen is read.
_OVERLAY_DRAW_JS = r"""
([id, attr, element, caption]) => {
  document.getElementById(id)?.remove();
  const root = document.createElement('div');
  root.id = id;
  root.setAttribute('aria-hidden', 'true');
  root.style.cssText = 'position:fixed;inset:0;pointer-events:none;z-index:2147483647;';
  const label = document.createElement('div');
  label.textContent = caption;
  label.style.cssText = 'position:fixed;left:12px;bottom:12px;max-width:70%;padding:6px 10px;' +
    'background:#c2185b;color:#fff;font:600 14px/1.3 system-ui,sans-serif;border-radius:6px;' +
    'box-shadow:0 2px 8px rgba(0,0,0,.3);';
  root.appendChild(label);
  if (element !== null) {
    const find = (at) => at.querySelector('[' + attr + '="' + element + '"]')
      || Array.from(at.querySelectorAll('*')).reduce((hit, e) => hit || (e.shadowRoot ? find(e.shadowRoot) : null), null);
    const el = find(document);
    if (el) {
      el.scrollIntoView({block: 'nearest', inline: 'nearest'});
      const r = el.getBoundingClientRect();
      const box = document.createElement('div');
      box.style.cssText = 'position:fixed;border:3px solid #c2185b;border-radius:6px;' +
        'background:rgba(194,24,91,.12);left:' + (r.left - 4) + 'px;top:' + (r.top - 4) + 'px;' +
        'width:' + (r.width + 8) + 'px;height:' + (r.height + 8) + 'px;';
      root.appendChild(box);
    }
  }
  document.documentElement.appendChild(root);
}
"""
_OVERLAY_CLEAR_JS = "(id) => document.getElementById(id)?.remove()"

# Runs before the page's own scripts in every page and frame: remembers the elements that get a click handler from
# a script (jQuery's .click(), Vue's @click), in a WeakSet, without touching the page. Piwigo's 'Create a first album'
# is an <a> with no address, no pointer and a jQuery handler: until 2026-12-07 it was not listed, and the website run
# could not create an album.
_CLICK_MARK_JS = r"""
(() => {
  if (window.__parityClickables) return;
  const marked = new WeakSet();
  Object.defineProperty(window, '__parityClickables', { value: marked });
  const add = EventTarget.prototype.addEventListener;
  EventTarget.prototype.addEventListener = function (type, listener, options) {
    if (type === 'click' && this instanceof Element) marked.add(this);
    return add.call(this, type, listener, options);
  };
})();
"""

# Runs inside the page. Returns plain data; touches nothing except the tagging attribute.
# A row of a list in a text editor, by its own tick box (see `drawnBoxes` below).
_DRAWN_BOXES = '[contenteditable="true"] li > input[type=checkbox], [contenteditable=""] li > input[type=checkbox]'

_COLLECT_JS = r"""
([attr, maxElements, alertSelectors, firstId = 0]) => {
  // A page can hold a part of itself in an open shadow root, which querySelectorAll and innerText leave out: all of wger's
  // content (routines, plans) is in one, and its website runs saw the menu and nothing else (2026-12-29). `all` looks in
  // there too, in the order of the page; `up` is closest() across the border. A page without one is read as before.
  const inside = (root) => Array.prototype.filter.call(root.querySelectorAll('*'), (el) => el.shadowRoot);
  const shadowed = inside(document).length > 0;
  const deep = (root, sel) => {
    const found = [];
    for (const el of root.querySelectorAll('*')) {
      if (el.matches(sel)) found.push(el);
      if (el.shadowRoot) for (const inner of deep(el.shadowRoot, sel)) found.push(inner);
    }
    return found;
  };
  const all = (sel) => shadowed ? deep(document, sel) : document.querySelectorAll(sel);
  const up = (el, sel) => {
    for (let at = el; at; at = at.getRootNode().host) {
      const hit = at.closest(sel);
      if (hit) return hit;
    }
    return null;
  };
  for (const el of all('[' + attr + ']')) el.removeAttribute(attr);

  const drawnBoxes = '[contenteditable="true"] li > input[type=checkbox], [contenteditable=""] li > input[type=checkbox]';
  const norm = (s) => (s || '').replace(/\s+/g, ' ').trim();
  const cut = (s, n) => (s.length > n ? s.slice(0, n - 1) + '…' : s);
  const visible = (el) => {
    const r = el.getBoundingClientRect();
    if (r.width < 1 || r.height < 1) return false;
    const cs = getComputedStyle(el);
    if (cs.visibility === 'hidden' || cs.display === 'none') return false;
    if (up(el, '[aria-hidden="true"], [inert]')) return false;
    return true;
  };

  const INTERACTIVE_ROLES = new Set(['button', 'link', 'textbox', 'searchbox', 'checkbox', 'radio',
    'switch', 'combobox', 'menuitem', 'menuitemcheckbox', 'menuitemradio', 'tab', 'option']);

  const focusable = (el) => {
    const t = el.getAttribute('tabindex');
    return t !== null && Number(t) >= 0;
  };
  // A click handler set by a script (see _CLICK_MARK_JS) or by an onclick attribute or property.
  const handled = (el) => !!(window.__parityClickables && window.__parityClickables.has(el))
    || typeof el.onclick === 'function';
  // A focusable element that opens something (a menu button built from a <div>, for example).
  const opensPopup = (el) => focusable(el)
    && (el.hasAttribute('aria-expanded') || el.hasAttribute('aria-haspopup'));

  const roleOf = (el) => {
    const explicit = (el.getAttribute('role') || '').trim().toLowerCase();
    if (explicit) {
      if (INTERACTIVE_ROLES.has(explicit)) return explicit;
      return opensPopup(el) ? 'menu' : null;
    }
    const tag = el.tagName.toLowerCase();
    // An <a> without href that shows a pointer is a scripted link: qBittorrent's menu bar and toolbar ("Add Torrent
    // Link...") are all of this kind, and the agent could not add a torrent on the website (2026-12-07).
    if (tag === 'a') return (el.hasAttribute('href') || focusable(el) || getComputedStyle(el).cursor === 'pointer'
      || handled(el)) ? 'link' : null;
    if (tag === 'button' || tag === 'summary') return 'button';
    if (tag === 'select') return 'select';
    if (tag === 'textarea') return 'textbox';
    if (tag === 'input') {
      const type = (el.getAttribute('type') || 'text').toLowerCase();
      if (type === 'hidden' || type === 'file') return null;
      if (type === 'checkbox') return 'checkbox';
      if (type === 'radio') return 'radio';
      if (type === 'submit' || type === 'button' || type === 'reset' || type === 'image') return 'button';
      return 'textbox';
    }
    if (el.isContentEditable) return 'textbox';
    // A table row that takes the focus from script (tabindex, even -1) is a row of a data grid that is selected by
    // clicking it: qBittorrent's torrent list (2026-12-07). Without it the whole table was one 'clickable'.
    if (tag === 'tr' && el.hasAttribute('tabindex') && el.closest('tbody')) return 'clickable';
    return opensPopup(el) ? 'button' : null;
  };

  const labelText = (el) => {
    if (el.labels && el.labels.length) return norm(el.labels[0].innerText);
    const wrap = el.closest('label');
    return wrap ? norm(wrap.innerText) : '';
  };

  // Form libraries often put a <label> beside a custom control instead of linking it.
  // Look for a label or legend that sits before the control in a nearby ancestor.
  const nearbyLabel = (el) => {
    let node = el;
    for (let depth = 0; depth < 3 && node.parentElement; depth++) {
      const parent = node.parentElement;
      for (const child of parent.children) {
        if (child === node) break;
        const tag = child.tagName.toLowerCase();
        if ((tag === 'label' && !child.getAttribute('for')) || tag === 'legend') {
          const text = norm(child.innerText);
          if (text) return text;
        }
      }
      node = parent;
    }
    return '';
  };

  // A form row whose label is plain text beside the field: Invoice Ninja's "Task Rate" was listed without a name,
  // like four other fields of its form, and the rate was typed into the public notes (inv-a, 2026-12-21). The text
  // before the field, in the nearest ancestor that has some, and only while that ancestor holds no other field.
  const FIELDS = 'input:not([type=hidden]), textarea, select, [contenteditable=""], [contenteditable="true"]';
  const rowLabel = (el) => {
    let node = el;
    for (let depth = 0; depth < 6 && node.parentElement; depth++) {
      const parent = node.parentElement;
      if (Array.prototype.some.call(parent.querySelectorAll(FIELDS), (f) => f !== el && !el.contains(f) && visible(f))) return '';
      let text = '';
      for (const child of parent.children) {
        if (child === node) break;
        if (visible(child)) text = norm(text + ' ' + norm(child.innerText));
      }
      text = text.replace(/\s*\*$/, '');
      if (text) return text.length <= 60 ? text : '';
      node = parent;
    }
    return '';
  };

  const nameOf = (el, role) => {
    const aria = norm(el.getAttribute('aria-label'));
    if (aria) return aria;
    const by = el.getAttribute('aria-labelledby');
    if (by) {
      const text = norm(by.split(/\s+/).map((id) => {
        const ref = (el.getRootNode().getElementById ? el.getRootNode() : document).getElementById(id);
        return ref ? ref.innerText : '';
      }).join(' '));
      if (text) return text;
    }
    const tag = el.tagName.toLowerCase();
    if (role === 'textbox' || role === 'searchbox' || role === 'select' || role === 'checkbox'
        || role === 'radio' || role === 'switch' || role === 'combobox') {
      const fromLabel = labelText(el) || nearbyLabel(el);
      if (fromLabel) return fromLabel;
      const placeholder = norm(el.getAttribute('placeholder'));
      if (placeholder) return placeholder;
      const title = norm(el.getAttribute('title'));
      if (title) return title;
      const attrName = norm(el.getAttribute('name'));
      if (attrName) return attrName;
      if (norm(el.id)) return norm(el.id);
      // Last resort for an unlabelled custom control: its own text, then its container's.
      const own = tag === 'input' || tag === 'textarea' || tag === 'select' ? '' : norm(el.innerText);
      if (own) return own;
      const around = el.parentElement ? norm(el.parentElement.innerText) : '';
      return (around.length <= 80 ? around : '') || rowLabel(el);
    }
    if (tag === 'input') {
      const value = norm(el.value);
      if (value) return value;
    }
    const text = norm(el.innerText);
    if (text) return text;
    const title = norm(el.getAttribute('title')) || norm(el.getAttribute('data-tooltip-content'));
    if (title) return title;
    const img = el.querySelector('img[alt]');
    if (img && norm(img.getAttribute('alt'))) return norm(img.getAttribute('alt'));
    const svgTitle = el.querySelector('svg title');
    if (svgTitle && norm(svgTitle.textContent)) return norm(svgTitle.textContent);
    const svgLabel = el.querySelector('svg[aria-label]');
    if (svgLabel && norm(svgLabel.getAttribute('aria-label'))) return norm(svgLabel.getAttribute('aria-label'));
    if (tag === 'a') {
      try {
        const u = new URL(el.href, location.href);
        return 'link to ' + u.pathname + u.search;
      } catch (e) { /* fall through */ }
    }
    return '';
  };

  const bandOf = (el) => {
    const r = el.getBoundingClientRect();
    return [Math.round(r.top + scrollY), Math.round(r.bottom + scrollY)];
  };

  const elements = [];
  let truncated = false;
  const candidates = all(
    'a, button, input, textarea, select, summary, [role], [tabindex], [contenteditable=""], [contenteditable="true"]');
  for (const el of candidates) {
    const role = roleOf(el);
    if (!role || !visible(el)) continue;
    if (elements.length >= maxElements) { truncated = true; break; }
    const tag = el.tagName.toLowerCase();
    const disabled = el.disabled === true || el.getAttribute('aria-disabled') === 'true';
    let value = '';
    let checked = null;
    let options = [];
    let actions = ['click'];
    if (role === 'textbox' || role === 'searchbox') {
      const isPassword = tag === 'input' && (el.getAttribute('type') || '').toLowerCase() === 'password';
      const current = (tag === 'input' || tag === 'textarea') ? (el.value || '') : norm(el.innerText);
      value = isPassword ? (current ? '•••' : '') : cut(current, 120);
      actions = ['type', 'click'];
    } else if (role === 'select') {
      options = Array.from(el.options).slice(0, 40).map((o) => cut(norm(o.textContent), 60));
      const selected = el.selectedOptions && el.selectedOptions[0];
      value = selected ? cut(norm(selected.textContent), 60) : '';
      actions = ['select'];
    } else if (role === 'checkbox' || role === 'radio' || role === 'switch') {
      if (tag === 'input') checked = el.checked === true;
      else checked = el.getAttribute('aria-checked') === 'true';
    } else if (role === 'combobox') {
      // A custom dropdown shows its current choice as its text; a search box holds it as its value.
      if (tag === 'input') {
        value = cut(el.value || '', 60);
        actions = ['type', 'click'];
      } else {
        value = cut(norm(el.innerText), 60);
      }
    }
    const id = firstId + elements.length;
    el.setAttribute(attr, String(id));
    elements.push({ id, band: bandOf(el), role, name: cut(nameOf(el, role), 100), value, checked, options, actions,
      enabled: !disabled, focused: el === (el.getRootNode().activeElement || null),
      required: !!el.required || el.getAttribute("aria-required") === "true",
      invalid: el.matches(".is-invalid, [aria-invalid=true]"),
      selected: el.getAttribute("aria-selected") === "true",
      group: cut(norm(el.closest("fieldset")?.querySelector("legend")?.innerText || ""), 60) });
  }

  // The tick boxes of a list in a text editor whose real input is hidden and whose square is painted on the row: only a click
  // on that square ticks it, not one on the text. Nextcloud's editor listed none of them, and the website run of a report about
  // ticking them tried 57 steps in vain (Deck #1720, 2026-12-23). The rows get no mark of ours: an editor that watches its own
  // text draws them anew, without it. They are found by their place among the boxes instead (`drawn`).
  Array.from(all(drawnBoxes)).forEach((box, nth) => {
    const row = box.parentElement;
    if (visible(box) || !visible(row)) return;
    if (elements.length >= maxElements) { truncated = true; return; }
    const label = Array.from(row.children).find((child) => child !== box && visible(child));
    const r = row.getBoundingClientRect(), l = label ? label.getBoundingClientRect() : r;
    if (l.left - r.left < 6) return;  // no square beside the text
    elements.push({ id: firstId + elements.length, band: bandOf(row), role: 'checkbox',
      name: cut(norm((label || row).innerText), 100), value: '',
      checked: row.hasAttribute('data-checked') ? row.getAttribute('data-checked') === 'true' : box.checked === true,
      options: [], actions: ['click'], enabled: true, drawn: [nth, (l.left - r.left) / 2, Math.min(r.height / 2, 14)] });
  });

  // Cards, rows and tiles built from plain <div>s: no link or button, but the page shows a pointer over them.
  // The outermost such element is listed as 'clickable', unless a link or button already contains it.
  if (elements.length < maxElements) {
    // p, label and i too: Piwigo's album picker is a <p> with a pointer and a script handler (2026-12-07).
    for (const el of all('div, li, tr, article, section, span, img, p, label, i')) {
      if (el.hasAttribute(attr) || !visible(el)) continue;
      // A handler alone counts only for a small control: short text and nothing to use inside it. An app's whole
      // page often has one (to close its menus), and listing it would hide everything in it.
      const small = () => norm(el.innerText).length <= 80
        && !el.querySelector('a, button, input, select, textarea, [role], [tabindex]');
      if (getComputedStyle(el).cursor !== 'pointer' && !(handled(el) && small())) continue;
      const parent = el.parentElement;
      if (parent && getComputedStyle(parent).cursor === 'pointer') continue;
      if (up(el, '[' + attr + ']')) continue;
      // A photo in a grid: a box without a word that holds one picture goes by the picture's name. Immich 1.83 shows its
      // photos so, with the pointer only while the mouse is over one: none was listed, and two website runs of 41 and 52
      // steps could not open a photo (immich-4691, 2026-12-24).
      const pictures = el.tagName === 'IMG' ? [] : Array.from(el.querySelectorAll('img')).filter(visible);
      const label = norm(el.innerText) || norm(el.getAttribute('alt')) || norm(el.getAttribute('aria-label'))
        || norm(el.getAttribute('title')) || (pictures.length === 1 ? norm(pictures[0].getAttribute('alt')) : '');
      if (!label) continue;
      if (elements.length >= maxElements) { truncated = true; break; }
      const id = firstId + elements.length;
      el.setAttribute(attr, String(id));
      elements.push({ id, band: bandOf(el), role: 'clickable', name: cut(label, 100), value: '', checked: null, options: [],
        actions: ['click'], enabled: true });
    }
  }

  const alertQuery = ['[role="alert"]', '[role="status"]', '[aria-live="polite"]',
    '[aria-live="assertive"]'].concat(alertSelectors).join(', ');
  // An open dialog marks all the rest of the page aria-hidden, a message that is drawn over it included: BeeCount said
  // "Please select a ledger from the top first" and the agent was told that nothing had happened (beecount-574,
  // 2026-12-30). Such a message counts while it is what the eye sees at its place; one behind the dialog does not.
  const over = (el) => {
    const cs = getComputedStyle(el), r = el.getBoundingClientRect();
    if (r.width < 1 || r.height < 1 || cs.visibility === 'hidden' || el.getAttribute('aria-hidden') === 'true') return false;
    const hit = document.elementFromPoint(r.x + r.width / 2, r.y + r.height / 2);
    return !!hit && el.contains(hit);
  };
  // Spread, not Array.from(new Set(...)): some sites replace Array.from (qBittorrent's MooTools wraps a Set in an
  // array instead of converting it), which turned this list into [Set].
  const alerts = [...new Set(Array.prototype.slice.call(all(alertQuery))
    .filter((e) => visible(e) || over(e)).map((e) => cut(norm(e.innerText), 300)).filter(Boolean))];
  const headings = Array.from(all('h1, h2, h3'))
    .filter(visible).map((e) => cut(norm(e.innerText), 120)).filter(Boolean).slice(0, 12);
  const main = document.querySelector('main, [role="main"]') || document.body;
  const inShadow = (root) => inside(root).filter(visible).map((host) => Array.from(host.shadowRoot.children)
    .filter((e) => !/^(STYLE|SCRIPT|LINK|TEMPLATE)$/.test(e.tagName) && visible(e)).map((e) => e.innerText).join(' ')
    + ' ' + inShadow(host.shadowRoot)).join(' ');
  const text = main ? cut(norm(main.innerText + (shadowed ? ' ' + inShadow(main) : '')), 1500) : '';

  const groups = Array.from(all(
    "tr, [role=row], .list-group-item, .card-body, .form-group, [role=listitem], [role=status], .product-info"))
    .filter(visible).map(e => norm(e.innerText)).filter(t => t && t.length < 240);
  // Project only cells from one visible row using the visible column headers.
  // Exclude extra columns such as a product group, row number or expiry date.
  for (const table of all("table")) {
    const head = table.tHead?.rows[0];
    if (!head || !visible(head)) continue;
    const headers = [...head.cells].map(c => visible(c) ? norm(c.innerText).toLowerCase() : "");
    const product = headers.indexOf("product");
    const amount = headers.findIndex(s => /^(amount|stock amount|quantity)$/.test(s));
    if (product < 0 || amount < 0 || [...head.cells].some(c => c.colSpan !== 1)) continue;
    for (const body of table.tBodies) for (const row of body.rows) {
      if (!visible(row) || row.cells.length !== headers.length) continue;
      const p = row.cells[product], a = row.cells[amount];
      if (visible(p) && visible(a)) groups.push(norm(p.innerText + " " + a.innerText));
    }
  }
  // A detail card can be long. Keep its own heading plus each visible labelled value,
  // never concatenating unrelated rows or looking outside the nearest card.
  for (const card of all(".card-body, [role=region], [role=article]")) {
    const names = [...card.querySelectorAll("h2,h3,[role=heading]")].filter(visible);
    if (names.length !== 1) continue;
    for (const label of card.querySelectorAll(":scope > strong, :scope > dt")) {
      const value = label.nextElementSibling;
      if (value && visible(label) && visible(value) && /^(SPAN|DD)$/.test(value.tagName)) {
        groups.push(norm([names[0].innerText, label.innerText, value.innerText].join(" ")));
      }
    }
  }
  for (const e of all(".invalid-feedback, .field-validation-error, [aria-live=assertive]")) {
    if (visible(e) && norm(e.innerText)) alerts.push(cut(norm(e.innerText), 180));
  }
  return { url: location.href, title: document.title, elements, alerts, headings, text, truncated, groups };
}
"""

_QUIET_JS = """() => {
  if (!document.body) return '0';
  let nodes = 0, letters = document.body.innerText.length;
  const count = (root) => { for (const el of root.querySelectorAll('*')) { nodes++;
    if (el.shadowRoot) { letters += el.shadowRoot.textContent.length; count(el.shadowRoot); } } };
  count(document);
  return letters + ':' + nodes;
}"""


# How far the page, or else its biggest scrolling area, is scrolled: 'page at the top', 'page at 45%',
# 'area at the end'; '' when nothing on the page scrolls.
_SCROLL_POSITION_JS = """
() => {
  const say = (name, el) => {
    const room = el.scrollHeight - el.clientHeight;
    const pct = Math.round(100 * el.scrollTop / room);
    return pct <= 0 ? `${name} at the top` : (pct >= 99 ? `${name} at the end` : `${name} at ${pct}%`);
  };
  const root = document.scrollingElement || document.documentElement;
  if (root.scrollHeight > root.clientHeight + 4) return say('page', root);
  let target = null, best = 0;
  const every = (root) => Array.from(root.querySelectorAll('*')).flatMap((el) => el.shadowRoot ? [el, ...every(el.shadowRoot)] : [el]);
  for (const el of every(document)) {
    const style = getComputedStyle(el);
    if (!/(auto|scroll)/.test(style.overflowY) || el.scrollHeight <= el.clientHeight + 4) continue;
    const r = el.getBoundingClientRect();
    if (r.width < 40 || r.height < 40 || r.bottom <= 0 || r.top >= innerHeight) continue;
    if (r.width * r.height > best) { best = r.width * r.height; target = el; }
  }
  return target ? say('area', target) : '';
}
"""

# Returns 'page', 'container', 'edge' (a scrollable area that cannot go further) or 'none'.
_SCROLL_SCRIPT = """
(dy) => {
  const root = document.scrollingElement || document.documentElement;
  if (root.scrollHeight > root.clientHeight + 4) {
    const before = root.scrollTop;
    root.scrollBy(0, dy);
    if (root.scrollTop !== before) return 'page';
  }
  let target = null, best = 0;
  const every = (root) => Array.from(root.querySelectorAll('*')).flatMap((el) => el.shadowRoot ? [el, ...every(el.shadowRoot)] : [el]);
  for (const el of every(document)) {
    const style = getComputedStyle(el);
    if (!/(auto|scroll)/.test(style.overflowY) || el.scrollHeight <= el.clientHeight + 4) continue;
    const r = el.getBoundingClientRect();
    if (r.width < 40 || r.height < 40 || r.bottom <= 0 || r.top >= innerHeight) continue;
    const area = r.width * r.height;
    if (area > best) { best = area; target = el; }
  }
  if (!target) return 'none';
  const before = target.scrollTop;
  target.scrollBy(0, dy);
  return target.scrollTop !== before ? 'container' : 'edge';
}
"""


# Whether the middle of a control is the control itself, something inside it, or one of its labels: what a click
# on that spot reaches (elementFromPoint gives the topmost element there; null outside the window).
_OWN_SPOT_JS = """(el) => {
  const r = el.getBoundingClientRect();
  const root = el.getRootNode();
  const top = (root.elementFromPoint ? root : document).elementFromPoint(r.left + r.width / 2, r.top + r.height / 2);
  if (!top) return false;
  if (top === el || el.contains(top)) return true;
  const labels = el.labels || [];
  for (let i = 0; i < labels.length; i++) {
    if (labels[i] === top || labels[i].contains(top)) return true;
  }
  return false;
}"""


WEB_PICTURE_GRID = (32, 64)  # samples across and down, as on Android


def picture_signature_png(png: bytes) -> str:
    """A short signature of a page screenshot (PNG), or '' if it cannot be read.

    For a page that lists no controls and no text, such as Komga's web reader, which draws each page as one picture
    (2026-12-20): without it every page looked the same, page turns counted as having no effect and the loop guard
    stopped the website run. Like the Android signature it samples a 32 x 64 grid and keeps the top 4 bits of each
    colour, so smoothing and tiny animations do not count as a change."""
    try:
        from io import BytesIO

        from PIL import Image
        image = Image.open(BytesIO(png)).convert("RGB")
    except Exception:
        return ""
    width, height = image.size
    if not width or not height:
        return ""
    columns, rows = WEB_PICTURE_GRID
    samples = bytearray()
    for row in range(rows):
        y = (2 * row + 1) * height // (2 * rows)
        for column in range(columns):
            x = (2 * column + 1) * width // (2 * columns)
            r, g, b = image.getpixel((x, y))
            samples += bytes((r >> 4, g >> 4, b >> 4))
    return hashlib.sha256(bytes(samples)).hexdigest()[:16]

# Whether an element is a field that a text can be put into.
_TAKES_TEXT_JS = "(el) => /^(INPUT|TEXTAREA|SELECT)$/.test(el.tagName) || el.isContentEditable"
# Whether the input that takes the keys now is this field, or lies over it (Flutter's own input).
_TYPES_HERE_JS = """(el) => {
  const at = document.activeElement;
  if (!at || !/^(INPUT|TEXTAREA)$/.test(at.tagName)) return false;
  const own = el.getBoundingClientRect(), its = at.getBoundingClientRect();
  const x = own.x + own.width / 2, y = own.y + own.height / 2;
  return at === el || (its.left <= x && x <= its.right && its.top <= y && y <= its.bottom);
}"""


class WebDriver:
    platform = "web"
    # Boxes the page paints itself, as last read: element id -> page or frame, place among the boxes, spot in the row.
    _drawn: Mapping[int, tuple[Any, ...]] = MappingProxyType({})

    def __init__(
        self,
        base_url: str,
        start_path: str = "/",
        storage_state: Path | None = None,
        headless: bool = True,
        alert_selectors: tuple[str, ...] = (),
        record_dir: Path | None = None,
        upload_files: tuple[Path, ...] = (),
        viewport: tuple[int, int] = (1280, 900),
        timezone: str = "",
    ) -> None:
        # Files given to the page when it opens the browser's file chooser (an upload form); none: the chooser is
        # left unanswered and the upload does not happen.
        self._upload_files = upload_files
        self.uploads: list[str] = []
        # Where the journey's video goes (recording.webm); None: no recording.
        self._record_dir = record_dir
        self.recordings: list[Path] = []
        self.recording_problems: list[str] = []
        self._viewport = {"width": viewport[0], "height": viewport[1]}
        self._timezone = timezone  # "": this computer's own
        self._base_url = base_url.rstrip("/")
        self._start_path = start_path
        self._storage_state = storage_state
        self._headless = headless
        self._alert_selectors = list(alert_selectors)
        self._pw: Any = None
        self._browser: Any = None
        self._context: Any = None
        self._page: Any = None
        self._before: Any = None  # the tab from which the one shown now was opened
        self._dialogs: list[str] = []
        self._console: list[str] = []  # browser console, page errors and failed requests: app-log.txt
        self._browser_version = ""
        self._never_idle = False
        self._outside: list[str] = []  # pages of other addresses the last action tried to open (not opened)

    def open(self) -> None:
        try:
            from playwright.sync_api import Error as PlaywrightError
            from playwright.sync_api import sync_playwright
        except ImportError as exc:
            raise EnvError("Playwright is not installed; run: ./run.sh setup-tools") from exc
        self._pw_error = PlaywrightError
        try:
            self._pw = sync_playwright().start()
            self._browser = self._pw.chromium.launch(headless=self._headless)
            self._browser_version = self._browser.version
            state = self._storage_state
            video: dict[str, Any] = {}
            if self._record_dir is not None:
                video = {"record_video_dir": str(self._record_dir / ".video"),
                         "record_video_size": self._viewport}
            self._context = self._browser.new_context(
                viewport=self._viewport,
                locale="en-US",
                timezone_id=self._timezone or None,
                storage_state=str(state) if state is not None and state.is_file() else None,
                **video,
            )
            self._context.set_default_timeout(_ACTION_TIMEOUT_MS)
            self._page = self._context.new_page()
            self._watch(self._page)
            self._context.on("page", self._on_new_page)
            self._keep_to_the_service(self._context)
            self._context.add_init_script(_CLICK_MARK_JS)
            self._page.goto(self._base_url + self._start_path, wait_until="domcontentloaded", timeout=30000)
        except PlaywrightError as exc:
            self.close()
            raise EnvError(f"could not start the browser session: {_first_line(exc)}") from exc

    def _watch(self, page: Any) -> None:
        def on_dialog(dialog: Any) -> None:
            self._dialogs.append(f"{dialog.type}: {dialog.message}")
            dialog.accept()

        page.on("dialog", on_dialog)
        page.on("filechooser", self._on_file_chooser)
        page.on("console", lambda message: self._console.append(f"console.{message.type}: {message.text}"))
        page.on("pageerror", lambda error: self._console.append(f"page error: {error}"))
        page.on("requestfailed", lambda request: self._console.append(
            f"request failed: {request.method} {request.url} ({request.failure})"))

    def _on_file_chooser(self, chooser: Any) -> None:
        """Answer the page's file chooser with the site's files (config/<site>/files/), as a person picks them."""
        if not self._upload_files:
            self._dialogs.append("a file chooser opened, but this site has no files to give it")
            return
        files, names = list(self._upload_files), {path.name for path in self._upload_files}
        if len(names) < len(files):  # files of one name lie in different folders: a person picks them one after the other
            files = [files[len(self.uploads) % len(files)]]
        elif not chooser.is_multiple():
            files = files[:1]
        chooser.set_files([str(path) for path in files])
        chosen = [path.name if len(names) == len(self._upload_files) else f"{path.parent.name}/{path.name}" for path in files]
        self.uploads += chosen
        self._dialogs.append("file chooser: chose " + ", ".join(chosen))

    def _keep_to_the_service(self, context: Any) -> None:
        """Pages of other addresses are not opened: the task is done on the service under test only. On
        2026-12-07 Piwigo's website run followed a footer link to piwigo.org in a new tab, could not get back, and
        spent its last 20 steps on the project's own website. Pictures, scripts and frames from elsewhere still
        load; only a page (a tab's own navigation) is stopped."""
        host = urlsplit(self._base_url).netloc
        context.route(re.compile("^https?://(?!" + re.escape(host) + "(?:[/?#]|$))"), self._route_outside)

    def _route_outside(self, route: Any, request: Any) -> None:
        if not request.is_navigation_request():
            route.continue_()
            return
        try:
            top = request.frame.parent_frame is None
        except self._pw_error:
            top = True  # a new tab's first page: its frame is not there yet
        if not top:
            route.continue_()  # a frame inside the page
            return
        self._outside.append(request.url)
        route.abort("blockedbyclient")

    def _back_on_the_service(self, page: Any, url: str) -> None:
        """After a stopped page: close the tab it opened, or leave the error page it left, so the agent is where
        it was."""
        if self._page is not page:
            try:
                self._page.close()
            except self._pw_error:
                pass
            self._page = page
        host = urlsplit(self._base_url).netloc
        if urlsplit(page.url).netloc == host:
            return
        try:
            page.go_back(wait_until="domcontentloaded", timeout=10000)
        except self._pw_error:
            pass
        if urlsplit(page.url).netloc != host and url:
            try:
                page.goto(url, wait_until="domcontentloaded", timeout=30000)
            except self._pw_error:
                pass

    def _on_new_page(self, page: Any) -> None:
        # A link opened a new tab: follow it, as a user would.
        self._watch(page)
        self._before, self._page = self._page, page

    def _left_dead_tab(self) -> bool:
        """Go back to the tab before, when the new one shows nothing and does not answer: a document (PDF) this browser cannot
        show. Paperless's preview did so; the next scroll waited an hour, until the whole run was stopped, and the memory of
        the run after it was wrong (paperless-mobile-303, 2027-01-01)."""
        before = self._before
        if before is None or before is self._page or before.is_closed():
            return False
        self._before, self._page = None, before
        self._dialogs.append("The link opened a document in a new tab that this browser cannot show. You are back on the page before it.")
        return True

    def _settle(self) -> None:
        """Wait until the page has loaded and its content has stopped changing."""
        page = self._page
        try:
            page.wait_for_load_state("load", timeout=15000)
        except self._pw_error:
            pass  # a slow page is still observable
        if not self._never_idle:
            try:
                page.wait_for_load_state("networkidle", timeout=2500)
            except self._pw_error:
                # Pages that keep a connection open (live notifications, for example) never
                # go idle. Stop waiting for that on later steps; the content check below
                # is what decides when the page has settled.
                self._never_idle = True
        previous = None
        for _ in range(12):
            try:
                current = page.evaluate(_QUIET_JS)
            except self._pw_error:
                current = None  # navigation in progress
            if current is not None and current == previous:
                return
            previous = current
            page.wait_for_timeout(150)

    def observe(self) -> Observation:
        if self._page is None:
            raise EnvError("the browser session is not open")
        self._clear_overlay()
        last_error: Exception | None = None
        for _ in range(4):
            self._settle()
            try:
                data = self._page.evaluate(_COLLECT_JS, [_ATTR, _MAX_ELEMENTS, self._alert_selectors])
            except self._pw_error as exc:
                last_error = exc  # the page navigated while we were reading it
                time.sleep(0.3)
                continue
            for raw in data["elements"]:
                raw["root"] = self._page
            self._add_frames(data)
            self._drawn = {raw["id"]: (raw["root"], *raw["drawn"]) for raw in data["elements"] if raw.get("drawn")}
            observation = self._to_observation(data)
            try:
                position = self._page.evaluate(_SCROLL_POSITION_JS) or ""
            except self._pw_error:
                position = ""  # a position is only a hint
            observation = replace(observation, scroll=str(position))
            if not observation.elements and not observation.text.strip():
                # Nothing listed and no text: the page is one picture (a reader). Its pixels tell a turned page from
                # the same page.
                try:
                    observation = replace(observation, picture=picture_signature_png(self._page.screenshot()))
                except self._pw_error:
                    if self._left_dead_tab():
                        return self.observe()
            return observation
        raise EnvError(f"could not read the page: {_first_line(last_error)}")

    def _add_frames(self, data: dict[str, Any]) -> None:
        """Add the visible embedded pages (same-origin iframes) to what was read from the page.

        Some sites open their forms as a page inside a dialog (grocy's unit conversion and recipe ingredient
        dialogs are iframes): without this, the dialog looked empty to the agent. Their elements are numbered
        after the page's own, their text is marked as being in a dialog, and act() finds them in their frame."""
        self._frames = []
        for frame in self._page.frames[1:]:
            try:
                box = frame.frame_element().bounding_box()
            except self._pw_error:
                continue
            if not box or box["width"] < 2 or box["height"] < 2:
                continue
            first = len(data["elements"])
            if first >= _MAX_ELEMENTS:
                break
            try:
                sub = frame.evaluate(_COLLECT_JS, [_ATTR, _MAX_ELEMENTS - first, self._alert_selectors, first])
            except self._pw_error:
                continue  # another origin, or the frame is navigating: not readable now
            self._frames.append(frame)
            for raw in sub["elements"]:
                raw["root"] = frame
            data["elements"] += sub["elements"]
            data["alerts"] += sub["alerts"]
            data["headings"] += sub["headings"]
            data.setdefault("groups", []).extend(sub.get("groups", []))
            if sub["text"]:
                data["text"] = (data["text"] + " | in a dialog: " + sub["text"]).strip(" |")
            data["truncated"] = data["truncated"] or sub["truncated"]

    def _locate(self, element_id: int | None) -> Any:
        """The element with this id: on the page, else in one of the embedded pages read last."""
        if element_id in self._drawn:
            root, nth, _x, _y = self._drawn[element_id]
            return root.locator(_DRAWN_BOXES).nth(nth).locator("xpath=..")
        selector = f'[{_ATTR}="{element_id}"]'
        locator = self._page.locator(selector)
        if locator.count() == 1:
            return locator
        for frame in getattr(self, "_frames", []):
            try:
                inner = frame.locator(selector)
                if inner.count() == 1:
                    return inner
            except self._pw_error:
                continue
        return locator

    def _to_observation(self, data: dict[str, Any]) -> Observation:
        elements = tuple(
            UiElement(
                id=raw["id"],
                role=raw["role"],
                name=raw["name"],
                value=raw["value"],
                enabled=raw["enabled"],
                checked=raw["checked"],
                actions=tuple(raw["actions"]),
                options=tuple(raw["options"]),
                focused=raw.get("focused", False), selected=raw.get("selected", False),
                required=raw.get("required", False), invalid=raw.get("invalid", False), group=raw.get("group", ""),
                band=tuple(raw["band"]) if raw.get("band") else None,
            )
            for raw in data["elements"]
        )
        parts = []
        if self._dialogs:
            parts.append("dialogs shown and accepted: " + " | ".join(self._dialogs))
            self._dialogs = []
        alerts = [alert for alert in data["alerts"] if isinstance(alert, str)]
        if alerts:
            parts.append("messages: " + " | ".join(alerts))
        if data["headings"]:
            parts.append("headings: " + " | ".join(data["headings"]))
        if data["text"]:
            parts.append("page text: " + data["text"])
        if data["truncated"]:
            parts.append(f"(only the first {_MAX_ELEMENTS} elements are listed)")
        url = urlsplit(data["url"])
        location = url.path + (f"?{url.query}" if url.query else "")
        return Observation(
            platform=self.platform,
            location=location,
            title=data["title"],
            elements=elements,
            text="\n".join(parts),
            groups=tuple(dict.fromkeys(data.get("groups", []))),
            messages=tuple(dict.fromkeys(alerts)), headings=tuple(data["headings"]),
            can_scroll=True,
        )

    def act(self, action: Action, observation: Observation) -> None:
        page = self._page
        where = page.url if page is not None else ""
        self._outside.clear()
        try:
            if action.type in ("click", "type", "select", "long_press"):
                locator = self._locate(action.element)
                if locator.count() != 1:
                    raise ActionError("the element is no longer on the page")
                element = observation.element(action.element)
                if action.type == "click" and action.element in self._drawn:
                    _root, _nth, x, y = self._drawn[action.element]
                    locator.click(position={"x": x, "y": y})
                elif action.type == "click":
                    self._click(locator, element)
                elif action.type == "long_press":
                    locator.click(delay=900)
                elif action.type == "type":
                    drawn = self._type_on_canvas(page, locator, action.text or "")
                    if not drawn:
                        locator = self._entry_of(page, locator)
                        locator.fill(action.text or "")
                    if action.text:
                        # fill() sets the value without a key press, so a list of suggestions that opens on a
                        # key (Grocy's product field, 2026-12-07: nothing appeared, the website run lost 20
                        # steps) stays shut. End moves only the cursor, as the last key of typing would.
                        try:
                            (page.keyboard.press("End") if drawn else locator.press("End", timeout=2000))
                        except self._pw_error:
                            pass  # the field went away (the value submitted a form): the text is in
                    if action.submit:
                        (page.keyboard.press("Enter") if drawn else locator.press("Enter"))
                else:
                    locator.select_option(label=action.text)
            elif action.type == "press":
                page.keyboard.press(action.text or "")
            elif action.type == "scroll" and action.direction in ("left", "right") and action.text:
                # One row, named by its text, dragged to that side; the last one when several show it.
                box = page.get_by_text(action.text).last.bounding_box()
                if box is None:
                    raise ActionError(f"no row on this page shows '{action.text}'")
                size = page.viewport_size or {"width": 1000, "height": 700}
                y, side = box["y"] + box["height"] / 2, -1 if action.direction == "left" else 1
                x = box["x"] + box["width"] / 2
                page.mouse.move(x, y)
                page.mouse.down()
                page.mouse.move(min(max(x + side * size["width"] * 0.4, 5), size["width"] - 5), y, steps=15)
                page.mouse.up()
            elif action.type == "scroll" and action.direction in ("left", "right"):
                # Sideways: the mouse wheel's horizontal axis at the middle of the window.
                size = page.viewport_size or {"width": 1000, "height": 700}
                page.mouse.move(size["width"] / 2, size["height"] / 2)
                page.mouse.wheel(700 if action.direction == "right" else -700, 0)
            elif action.type == "scroll":
                self._scroll(page, 700 if action.direction == "down" else -700)
            elif action.type == "back":
                page.go_back(wait_until="domcontentloaded")
                if where and page.url == "about:blank":  # the empty page a tab begins with: nothing there leads on
                    page.go_forward(wait_until="domcontentloaded")
                    if page.url == "about:blank":
                        page.goto(where, wait_until="domcontentloaded")
                    raise ActionError("there is no earlier page to go back to: this is the first page of the visit")
            elif action.type == "wait":
                page.wait_for_timeout(1000)
            else:
                raise ActionError(f"action '{action.type}' cannot be executed")
        except self._pw_error as exc:
            if self._outside:  # the action failed because the page it opened was stopped
                self._not_followed(page, where)
            raise ActionError(_first_line(exc)) from exc
        # Give a navigation started by this action time to begin before the next observe.
        page.wait_for_timeout(250)
        if self._outside:
            self._not_followed(page, where)

    def _entry_of(self, page: Any, locator: Any) -> Any:
        """The field that takes the text: the element itself, or the one that opens when it is clicked.

        Select2, a common search box, calls the text that shows its choice a "textbox"; the real field opens below it and
        has the focus then. A text for WooCommerce's customer failed three times (woocommerce-13399, 2026-12-31)."""
        if locator.evaluate(_TAKES_TEXT_JS):
            return locator
        opened = page.locator("*:focus")
        if not (opened.count() == 1 and opened.evaluate(_TAKES_TEXT_JS)):
            locator.click()
            page.wait_for_timeout(200)
        if opened.count() == 1 and opened.evaluate(_TAKES_TEXT_JS):
            return opened
        raise ActionError("this is not a field that takes a text, and none opened when it was clicked")

    def _type_on_canvas(self, page: Any, locator: Any, text: str) -> bool:
        """Type into a field of a website that Flutter draws; False on every other website.

        Flutter lists its fields for assistive programs, and typing goes to one input of its own, which it moves to the
        field that has the focus a moment later. A text put in before that landed in the field used last: KitchenOwl's
        password was added to the user name, and the right password was refused (kitchenowl-759, 2026-12-30). So the
        last field is left first, and the text waits until the input is at this one. Flutter's own input can be listed
        too, under the field it serves: it takes a text as any field does, and cannot be clicked."""
        if not page.evaluate("() => !!document.querySelector('flutter-view, flt-glass-pane')") or locator.evaluate(
                "(el) => el.classList.contains('flt-text-editing')"):
            return False
        page.evaluate("() => { const at = document.activeElement; if (at && at !== document.body) at.blur(); }")
        page.wait_for_timeout(200)
        locator.click()
        for _ in range(20):
            page.wait_for_timeout(100)
            if locator.evaluate(_TYPES_HERE_JS):
                break
        else:
            return False
        page.wait_for_timeout(200)
        page.keyboard.press("Control+A")
        if text:
            page.keyboard.insert_text(text)
        else:
            page.keyboard.press("Delete")
        return True

    def _not_followed(self, page: Any, where: str) -> None:
        leaving = urlsplit(self._outside[-1]).netloc or self._outside[-1]
        self._outside.clear()
        self._back_on_the_service(page, where)
        raise ActionError(f"not followed: it leads to {leaving}, outside the service under test "
                          f"({urlsplit(self._base_url).netloc}); the task is done on this service only")

    def _scroll(self, page: Any, dy: int) -> None:
        """Scroll the page, or, when the page itself does not move, the biggest scrollable area on it.

        An article or a list often sits in its own scrolling area; a plain mouse wheel at the corner of the
        window then moves nothing. If nothing scrolls by script either, the wheel is turned at the middle.
        """
        moved = page.evaluate(_SCROLL_SCRIPT, dy)
        if moved in ("none", "edge"):
            size = page.viewport_size or {"width": 1000, "height": 700}
            page.mouse.move(size["width"] / 2, size["height"] / 2)
            page.mouse.wheel(0, dy)

    def _click(self, locator: Any, element: UiElement | None) -> None:
        try:
            locator.click()
        except self._pw_error as first:
            # Styled checkboxes and radios are covered by their own label: clicking the same spot reaches
            # the label, which toggles the input. Only when that spot is really the control's or its label's:
            # on 2026-12-07 the forced click on Grocy's 'Never overdue' opened its Calendar page instead, so
            # something else was on top there. Then the control's own click() is used, as below.
            if element is not None and element.role in ("checkbox", "radio", "switch"):
                try:
                    own_spot = bool(locator.evaluate(_OWN_SPOT_JS, timeout=2000))
                except self._pw_error:
                    own_spot = False
                if own_spot:
                    locator.click(force=True)
                    return
            # A normal click times out when something covers the element (a banner, a fading layer). A
            # forced click would land on the cover and report success without touching the element, so
            # the element's own click() is used: it runs exactly the element's handler.
            try:
                locator.evaluate("(el) => el.click()", timeout=2000)
            except self._pw_error:
                raise first from None

    def highlight(self, action: Action, observation: Observation) -> None:
        """Outline the element about to be used and caption the step; pause when people watch."""
        if self._page is None:
            return
        what = action.type
        if action.type == "type":
            what = f'type "{action.text or ""}"'
        target = observation.element(action.element) if action.element is not None else None
        on = f' on {target.role} "{target.name}"' if target else ""
        caption = f"{what}{on} - {action.intent}"
        element = action.element if action.type in ("click", "type", "select", "long_press") else None
        try:
            self._page.evaluate(_OVERLAY_DRAW_JS, [_OVERLAY_ID, _ATTR, element, caption])
        except self._pw_error:
            return
        if not self._headless:
            self._page.wait_for_timeout(_SHOW_PAUSE_MS)

    def _clear_overlay(self) -> None:
        try:
            self._page.evaluate(_OVERLAY_CLEAR_JS, _OVERLAY_ID)
        except self._pw_error:
            pass  # navigation in progress: the overlay went with the old page

    def picture_allowed(self) -> bool:
        """The browser shows the test's own server and nothing else (picture.py)."""
        return self._page is not None

    def screenshot(self, path: Path) -> None:
        if self._page is not None:
            self._page.screenshot(path=str(path))

    def app_log(self) -> str:
        """The browser console, page errors and failed requests seen during the session."""
        return "\n".join(self._console)

    def save_storage(self, path: Path) -> None:
        """Save cookies and local storage, so later sessions start signed in."""
        path.parent.mkdir(parents=True, exist_ok=True)
        self._context.storage_state(path=str(path))

    def crash_report(self) -> str | None:
        return None

    def versions(self) -> dict[str, str]:
        return {"browser": f"chromium {self._browser_version}"}

    def close(self) -> None:
        videos: list[Any] = []
        if self._record_dir is not None and self._context is not None:
            try:  # one video per page of the journey (a link may open a second page)
                videos = [page.video for page in self._context.pages if page.video is not None]
            except Exception as exc:  # noqa: BLE001 - a missing video must never mask the real error
                self.recording_problems.append(f"no video: {_first_line(exc)}")
        for closer in (
            lambda: self._context and self._context.close(),  # Playwright writes the videos here
            lambda: self._save_videos(videos),
            lambda: self._browser and self._browser.close(),
            lambda: self._pw and self._pw.stop(),
        ):
            try:
                closer()
            except Exception:  # noqa: BLE001 - closing must never mask the real error
                pass
        self._pw = self._browser = self._context = self._page = None

    def _save_videos(self, videos: list[Any]) -> None:
        """recording.webm (and recording-2.webm, ... for further pages) in the journey's folder."""
        if self._record_dir is None:
            return
        for number, video in enumerate(videos, start=1):
            target = self._record_dir / ("recording.webm" if number == 1 else f"recording-{number}.webm")
            try:
                video.save_as(str(target))
                video.delete()
                self.recordings.append(target)
            except Exception as exc:  # noqa: BLE001
                self.recording_problems.append(f"could not save {target.name}: {_first_line(exc)}")
        shutil.rmtree(self._record_dir / ".video", ignore_errors=True)


def _first_line(exc: BaseException | None) -> str:
    text = str(exc) if exc is not None else "unknown error"
    return text.strip().splitlines()[0] if text.strip() else type(exc).__name__
