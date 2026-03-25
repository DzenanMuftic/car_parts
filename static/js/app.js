/**
 * Car Parts AI Assistant – Frontend
 *
 * Chat flow driven by SSE events from /api/chat:
 *   text        → append to current assistant bubble
 *   tool_start  → show "searching…" indicator
 *   parts       → render part cards
 *   done        → finalise turn
 *   error       → show error bubble
 */

/* =========================================================================
   State
   ========================================================================= */
const state = {
  history: [],          // [{role, content}, …] sent to /api/chat
  isStreaming: false,
  currentCar: {},       // brand/model/year/fuel_type/part_name filled as we go
  pendingOrderPart: null,
};

/* =========================================================================
   DOM helpers
   ========================================================================= */
const $ = (id) => document.getElementById(id);
const chat = $('chatMessages');

function scrollToBottom() {
  chat.scrollTop = chat.scrollHeight;
}

/* =========================================================================
   Chip bar (quick reply suggestions)
   ========================================================================= */
const BRAND_CHIPS = ['Volvo', 'BMW', 'Mercedes', 'Audi', 'Volkswagen', 'Toyota', 'Ford', 'Opel'];
const FUEL_CHIPS  = ['Diesel', 'Petrol', 'Electric', 'Hybrid'];
const PART_CHIPS  = ['Turbine', 'Alternator', 'Brake pads', 'Water pump', 'Timing belt', 'Injector'];

function renderChips(chips) {
  const bar = $('chipBar');
  bar.innerHTML = '';
  chips.forEach(label => {
    const btn = document.createElement('button');
    btn.textContent = label;
    btn.className = [
      'px-3 py-1.5 rounded-full text-xs font-medium border transition-colors',
      'bg-white border-brand-300 text-brand-700 hover:bg-brand-50 active:bg-brand-100',
    ].join(' ');
    btn.onclick = () => sendMessage(label);
    bar.appendChild(btn);
  });
}

function clearChips() {
  $('chipBar').innerHTML = '';
}

/* =========================================================================
   Message rendering
   ========================================================================= */

function appendMessage(role, contentHtml, opts = {}) {
  const wrapper = document.createElement('div');
  wrapper.className = 'flex animate-fade-in ' + (role === 'user' ? 'justify-end' : 'justify-start');

  const bubble = document.createElement('div');
  bubble.className = [
    'max-w-[80%] md:max-w-[70%] rounded-2xl px-4 py-3 text-sm leading-relaxed shadow-sm',
    role === 'user'
      ? 'bg-brand-600 text-white rounded-br-sm'
      : 'bg-white text-slate-800 border border-slate-100 rounded-bl-sm',
  ].join(' ');

  if (opts.id) bubble.id = opts.id;
  bubble.innerHTML = '<div class="msg-content">' + contentHtml + '</div>';

  if (opts.extraContent) {
    bubble.appendChild(opts.extraContent);
  }

  wrapper.appendChild(bubble);

  if (role === 'user') {
    const avatar = document.createElement('div');
    avatar.className = 'w-7 h-7 rounded-full bg-brand-200 text-brand-700 flex items-center justify-center text-xs font-bold ml-2 flex-shrink-0 mt-auto';
    avatar.textContent = 'You';
    wrapper.appendChild(avatar);
  } else {
    const avatar = document.createElement('div');
    avatar.className = 'w-7 h-7 rounded-full bg-brand-900 flex items-center justify-center text-xs mr-2 flex-shrink-0 mt-auto';
    avatar.innerHTML = '<i data-lucide="bot" class="w-4 h-4 text-brand-300"></i>';
    wrapper.insertBefore(avatar, bubble);
  }

  chat.appendChild(wrapper);
  scrollToBottom();
  if (typeof lucide !== 'undefined') lucide.createIcons({ nodes: [wrapper] });
  return bubble;
}

function appendTypingIndicator() {
  const id = 'typing-' + Date.now();
  const el = appendMessage('assistant', `
    <div class="flex items-center gap-1 py-1">
      <span class="w-2 h-2 bg-slate-400 rounded-full animate-bounce" style="animation-delay:0ms"></span>
      <span class="w-2 h-2 bg-slate-400 rounded-full animate-bounce" style="animation-delay:150ms"></span>
      <span class="w-2 h-2 bg-slate-400 rounded-full animate-bounce" style="animation-delay:300ms"></span>
    </div>`, { id });
  return id;
}

function removeById(id) {
  const el = document.getElementById(id);
  if (el) el.closest('.flex')?.remove();
}

/** Very light markdown → HTML */
function mdToHtml(text) {
  return text
    .replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;')
    .replace(/\*\*(.+?)\*\*/g, '<strong>$1</strong>')
    .replace(/\*(.+?)\*/g, '<em>$1</em>')
    .replace(/`(.+?)`/g, '<code>$1</code>')
    .replace(/^## (.+)$/gm, '<h2 class="font-bold text-base mt-2">$1</h2>')
    .replace(/^### (.+)$/gm, '<h3 class="font-semibold mt-2">$1</h3>')
    .replace(/^- (.+)$/gm, '<li>$1</li>')
    .replace(/(<li>.*<\/li>)/gs, '<ul>$1</ul>')
    .replace(/\n\n+/g, '</p><p>')
    .replace(/\n/g, '<br>')
    .replace(/^(?!<)(.+)$/gm, (_, m) => m ? m : '');
}

/* =========================================================================
   Tool indicator
   ========================================================================= */

function appendToolIndicator(toolName) {
  const id = 'tool-' + Date.now();
  const label = toolName === 'search_car_parts'
    ? '<i data-lucide="search" class="w-3 h-3 inline-block mr-1"></i> Searching silux.hr…'
    : '<i data-lucide="car" class="w-3 h-3 inline-block mr-1"></i> Loading car data…';
  appendMessage('assistant', `<span class="text-slate-500 italic text-xs">${label}</span>`, { id });
  return id;
}

/* =========================================================================
   Part cards
   ========================================================================= */

const EUR_TO_KM = 1.95583;

function toKM(eurPrice) {
  if (eurPrice == null) return null;
  return Math.round((parseFloat(eurPrice) * EUR_TO_KM + 100) * 100) / 100;
}

function renderPartCards(parts, carInfo) {
  const panel = $('partsPanel');
  const grid  = $('partsGrid');
  const title = $('partsPanelTitle');

  // Filter out unavailable parts
  const available = parts.filter(p => p.available !== false &&
    !(p.availability_text || '').toLowerCase().includes('nema'));

  title.textContent = `Found ${available.length} result${available.length !== 1 ? 's' : ''} – ${carInfo.brand} ${carInfo.model} ${carInfo.year_range || carInfo.year || ''}`.trim().replace(/ –\s*$/, '');
  grid.innerHTML = '';

  if (available.length === 0) {
    panel.classList.add('hidden');
    return;
  }

  available.forEach(part => {
    const card = document.createElement('div');
    card.className = 'bg-white border border-slate-200 rounded-xl overflow-hidden shadow-sm hover:shadow-md transition-shadow flex flex-col';

    const price  = toKM(part.price_with_margin ?? part.price);
    const orig   = toKM(part.original_price ?? null);
    const cur    = 'KM';
    const avail  = true;
    const imgSrc = part.image || '';

    card.innerHTML = `
      <div class="aspect-video bg-slate-100 flex items-center justify-center overflow-hidden">
        ${imgSrc
          ? `<img src="${escHtml(imgSrc)}" alt="${escHtml(part.name)}"
                  class="w-full h-full object-cover"
                  onerror="this.parentElement.innerHTML='<i data-lucide=\'wrench\' class=\'w-8 h-8 text-slate-400\'></i>'" />`
          : '<i data-lucide="wrench" class="w-8 h-8 text-slate-400"></i>'}
      </div>
      <div class="p-3 flex flex-col flex-1">
        <p class="text-xs font-semibold text-slate-800 leading-snug line-clamp-2 mb-1">${escHtml(part.name)}</p>
        <div class="flex items-center gap-1 mb-2">
          <span class="inline-block w-2 h-2 rounded-full ${avail ? 'bg-green-400' : 'bg-red-400'}"></span>
          <span class="text-xs ${avail ? 'text-green-600' : 'text-red-500'}">${escHtml(part.availability_text || (avail ? 'In stock' : 'Out of stock'))}</span>
        </div>
        ${price
          ? `<div class="mt-auto">
               <p class="text-brand-600 font-bold text-sm">${formatPrice(price, cur)}</p>
               ${orig && orig !== price ? `<p class="text-slate-400 text-xs line-through">${formatPrice(orig, cur)}</p>` : ''}
               <p class="text-slate-400 text-xs">incl. 20% margin</p>
             </div>`
          : '<p class="text-xs text-slate-400 mt-auto">Price on request</p>'}
        <button
          class="mt-2 w-full bg-brand-600 hover:bg-brand-700 text-white rounded-lg py-1.5 text-xs font-semibold transition-colors flex items-center justify-center gap-1 ${avail ? '' : 'opacity-50 cursor-not-allowed'}"
          ${avail ? '' : 'disabled'}
          onclick='openOrderModal(${JSON.stringify({
            part_name:      part.name,
            part_url:       part.url || '',
            part_image:     part.image || '',
            original_price: orig,
            final_price:    price,
            currency:       cur,
            car_brand:      carInfo.brand || '',
            car_model:      carInfo.model || '',
            car_year:       carInfo.year_range || carInfo.year || '',
            fuel_type:      carInfo.fuel_type || '',
          })})'
        >
          ${avail
            ? '<i data-lucide="shopping-cart" class="w-3 h-3"></i> Order'
            : '<i data-lucide="x-circle" class="w-3 h-3"></i> Out of stock'}
        </button>
        ${part.url
          ? `<a href="${escHtml(part.url)}" target="_blank" rel="noopener"
                class="mt-1 flex items-center justify-center gap-1 text-brand-500 hover:underline text-xs">
               <i data-lucide="external-link" class="w-3 h-3"></i> View on silux.hr
             </a>`
          : ''}
      </div>`;

    grid.appendChild(card);
    if (typeof lucide !== 'undefined') lucide.createIcons({ nodes: [card] });
  });

  panel.classList.remove('hidden');
  // Scroll chat slightly so panel is visible
  scrollToBottom();
}

function escHtml(str) {
  if (!str) return '';
  return String(str)
    .replace(/&/g,'&amp;').replace(/</g,'&lt;').replace(/>/g,'&gt;')
    .replace(/"/g,'&quot;').replace(/'/g,'&#39;');
}

function formatPrice(val, cur) {
  if (!val && val !== 0) return 'N/A';
  const n = parseFloat(val);
  return isNaN(n) ? 'N/A' : `${n.toFixed(2)} ${cur}`;
}

/* =========================================================================
   Sidebar tracker
   ========================================================================= */

const trackFields = ['brand', 'model', 'year', 'fuel', 'part'];

function updateTracker() {
  const c = state.currentCar;
  const map = {
    brand: c.brand,
    model: c.model,
    year:  c.year,
    fuel:  c.fuel_type,
    part:  c.part_name,
  };
  trackFields.forEach(f => {
    const val = map[f];
    const item = $(`track-${f}`);
    const valEl = $(`val-${f}`);
    if (val) {
      valEl.textContent = val;
      item.classList.remove('opacity-40');
      item.classList.add('opacity-100');
    }
  });
}

/* =========================================================================
   Sending messages
   ========================================================================= */

async function sendMessage(text) {
  if (state.isStreaming) return;
  const msg = (text || $('userInput').value).trim();
  if (!msg) return;

  $('userInput').value = '';
  clearChips();
  autoGrow($('userInput'));

  // User bubble
  appendMessage('user', escHtml(msg));

  // Update history
  state.history.push({ role: 'user', content: msg });

  // UI: disable input
  state.isStreaming = true;
  $('sendBtn').disabled = true;
  $('sendIcon').textContent = 'Wait…';
  $('spinIcon').classList.remove('hidden');

  // Typing indicator
  const typingId = appendTypingIndicator();

  let assistantText   = '';
  let assistantBubble = null;
  let toolIndicatorId = null;

  try {
    const resp = await fetch('/api/chat', {
      method:  'POST',
      headers: { 'Content-Type': 'application/json' },
      body:    JSON.stringify({ message: msg, history: state.history.slice(0, -1) }),
    });

    if (!resp.ok) throw new Error(`HTTP ${resp.status}`);

    const reader  = resp.body.getReader();
    const decoder = new TextDecoder();
    let   buffer  = '';

    removeById(typingId);

    while (true) {
      const { value, done } = await reader.read();
      if (done) break;

      buffer += decoder.decode(value, { stream: true });
      const lines = buffer.split('\n');
      buffer = lines.pop(); // keep incomplete line

      for (const line of lines) {
        if (!line.startsWith('data: ')) continue;
        const raw = line.slice(6).trim();
        if (!raw) continue;

        let event;
        try { event = JSON.parse(raw); }
        catch { continue; }

        handleEvent(event, {
          getOrCreateBubble() {
            if (!assistantBubble) {
              assistantBubble = appendMessage('assistant', '');
            }
            return assistantBubble;
          },
          setToolId(id) { toolIndicatorId = id; },
          getToolId()   { return toolIndicatorId; },
          // claude_agent_sdk delivers full text blocks (not char deltas)
          appendText(chunk) {
            assistantText += (assistantText ? '\n' : '') + chunk;
            const bubble  = this.getOrCreateBubble();
            const content = bubble.querySelector('.msg-content');
            content.innerHTML = mdToHtml(assistantText);
            scrollToBottom();
          },
        });
      }
    }

    // Add assistant response to history
    if (assistantText) {
      state.history.push({ role: 'assistant', content: assistantText });
    }

  } catch (err) {
    removeById(typingId);
    console.error(err);
    appendMessage('assistant', `<span class="text-red-500">⚠️ Error: ${escHtml(err.message)}</span>`);
  } finally {
    state.isStreaming = false;
    $('sendBtn').disabled = false;
    $('sendIcon').textContent = 'Send';
    $('spinIcon').classList.add('hidden');
  }
}

function handleEvent(event, ctx) {
  switch (event.type) {

    case 'text':
      ctx.appendText(event.content);
      break;

    case 'tool_start': {
      const id = appendToolIndicator(event.tool);
      ctx.setToolId(id);
      break;
    }

    case 'tool_done': {
      const tid = ctx.getToolId();
      if (tid) removeById(tid);
      // Update car state from search_car_parts calls
      if (event.tool === 'search_car_parts' && event.data?.success === false) {
        // Let Claude's text response handle the "no results" case
      }
      break;
    }

    case 'parts': {
      const parts   = event.parts || [];
      const carInfo = event.car  || {};
      // Merge into state
      Object.assign(state.currentCar, carInfo);
      updateTracker();
      if (parts.length > 0) {
        renderPartCards(parts, carInfo);
        // Suggest chip
        setTimeout(() => renderChips(['Search another part', 'Different year', 'Show orders']), 300);
      }
      break;
    }

    case 'error':
      appendMessage('assistant', `<span class="text-red-500">⚠️ ${escHtml(event.message)}</span>`);
      break;

    case 'done':
      // Offer chips based on conversation stage
      if (!state.currentCar.brand) {
        renderChips(['Volvo', 'BMW', 'Mercedes', 'Audi', 'Toyota', 'Ford']);
      } else if (!state.currentCar.fuel_type) {
        renderChips(['Diesel', 'Petrol', 'Electric', 'Hybrid']);
      } else if (!state.currentCar.part_name) {
        renderChips(['Turbine', 'Alternator', 'Brake pads', 'Water pump', 'Fuel pump', 'Timing belt']);
      }
      break;
  }
}

/* =========================================================================
   Order modal
   ========================================================================= */

function openOrderModal(partData) {
  state.pendingOrderPart = partData;

  $('o_part_name').value      = partData.part_name      || '';
  $('o_part_url').value       = partData.part_url       || '';
  $('o_part_image').value     = partData.part_image     || '';
  $('o_original_price').value = partData.original_price ?? '';
  $('o_final_price').value    = partData.final_price    ?? '';
  $('o_currency').value       = partData.currency       || 'KM';
  $('o_car_brand').value      = partData.car_brand      || '';
  $('o_car_model').value      = partData.car_model      || '';
  $('o_car_year').value       = partData.car_year       || '';
  $('o_fuel_type').value      = partData.fuel_type      || '';

  // Summary
  $('modalPartName').textContent  = partData.part_name || '';
  $('modalPartCar').textContent   = [partData.car_brand, partData.car_model, partData.car_year, partData.fuel_type].filter(Boolean).join(' · ');
  $('modalPartPrice').textContent = formatPrice(partData.final_price, partData.currency || 'KM') + ' (incl. 20% margin)';
  const img = $('modalPartImg');
  img.src = partData.part_image || '/static/noimg.svg';
  img.onerror = () => { img.src = '/static/noimg.svg'; };

  // Clear form
  ['o_customer_name','o_customer_email','o_customer_phone','o_notes'].forEach(id => $(id).value = '');

  $('orderModal').classList.remove('hidden');
}

function closeOrderModal() {
  $('orderModal').classList.add('hidden');
  state.pendingOrderPart = null;
}

async function submitOrder(e) {
  e.preventDefault();
  const btn = $('orderSubmitBtn');
  btn.disabled = true;
  btn.textContent = 'Placing order…';

  const payload = {
    part_name:      $('o_part_name').value,
    part_url:       $('o_part_url').value,
    part_image:     $('o_part_image').value,
    original_price: parseFloat($('o_original_price').value) || null,
    final_price:    parseFloat($('o_final_price').value)    || null,
    currency:       $('o_currency').value,
    car_brand:      $('o_car_brand').value,
    car_model:      $('o_car_model').value,
    car_year:       $('o_car_year').value,
    fuel_type:      $('o_fuel_type').value,
    customer_name:  $('o_customer_name').value,
    customer_email: $('o_customer_email').value,
    customer_phone: $('o_customer_phone').value,
    notes:          $('o_notes').value,
  };

  try {
    const resp = await fetch('/api/order', {
      method:  'POST',
      headers: { 'Content-Type': 'application/json' },
      body:    JSON.stringify(payload),
    });
    const data = await resp.json();
    if (data.success) {
      closeOrderModal();
      showToast(`✓ Order #${data.order_id} placed! We'll contact you soon.`);
      appendMessage('assistant',
        `<strong>Order placed! 🎉</strong><br>
         Your order for <em>${escHtml(payload.part_name)}</em> has been received (Order #${data.order_id}).<br>
         We'll contact you at <strong>${escHtml(payload.customer_email)}</strong> to confirm details.`
      );
      state.history.push({
        role: 'assistant',
        content: `Order #${data.order_id} placed for ${payload.part_name}.`
      });
    } else {
      throw new Error(data.error || 'Unknown error');
    }
  } catch (err) {
    showToast('❌ Failed to place order: ' + err.message, true);
  } finally {
    btn.disabled    = false;
    btn.textContent = 'Confirm Order';
  }
}

function showToast(msg, isError = false) {
  const toast = $('toast');
  toast.textContent = msg;
  toast.className = toast.className.replace(/bg-\w+-600/, isError ? 'bg-red-600' : 'bg-green-600');
  toast.classList.remove('hidden');
  setTimeout(() => toast.classList.add('hidden'), 4000);
  if (typeof lucide !== 'undefined') lucide.createIcons({ nodes: [toast] });
}

/* =========================================================================
   Textarea auto-grow
   ========================================================================= */

function autoGrow(el) {
  el.style.height = 'auto';
  el.style.height = Math.min(el.scrollHeight, 128) + 'px';
}

/* =========================================================================
   Boot
   ========================================================================= */

document.addEventListener('DOMContentLoaded', () => {
  const input = $('userInput');
  const btn   = $('sendBtn');

  input.addEventListener('input',   () => autoGrow(input));
  input.addEventListener('keydown', (e) => {
    if (e.key === 'Enter' && !e.shiftKey) {
      e.preventDefault();
      sendMessage();
    }
  });
  btn.addEventListener('click', () => sendMessage());

  // Close modal on backdrop click
  $('orderModal').addEventListener('click', (e) => {
    if (e.target === $('orderModal')) closeOrderModal();
  });

  // Welcome message + initial chips
  appendMessage('assistant', `
    <strong>Dobrodošli u AutoHub Parts!</strong><br>
    Vaš AI asistent za auto dijelove. Pronađite dijelove na <strong>silux.hr</strong> brzo i lako.<br><br>
    Možete me pitati na prirodnom jeziku, npr.:<br>
    <em>"Nadji mi farove za Golfa 2000 godiste"</em><br><br>
    Ili odaberite brend ispod:
  `);
  renderChips(['Volkswagen', 'BMW', 'Mercedes', 'Audi', 'Toyota', 'Ford', 'Opel', 'Škoda']);

  input.focus();
});
