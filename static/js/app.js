// MCP Hub — Client-side JS (minimal — HTMX + Alpine handle most interactions)

// Copy-to-clipboard for code blocks
document.addEventListener('DOMContentLoaded', () => {
  document.querySelectorAll('pre code').forEach((block) => {
    const btn = document.createElement('button');
    btn.textContent = 'Copy';
    btn.className =
      'absolute top-2 right-2 text-xs px-2 py-1 rounded bg-gray-700 hover:bg-gray-600 text-gray-300 transition-colors';
    const wrapper = document.createElement('div');
    wrapper.className = 'relative';
    block.parentNode.insertBefore(wrapper, block);
    wrapper.appendChild(block);
    wrapper.appendChild(btn);

    btn.addEventListener('click', async () => {
      await navigator.clipboard.writeText(block.textContent || '');
      btn.textContent = 'Copied!';
      setTimeout(() => (btn.textContent = 'Copy'), 2000);
    });
  });
});

// Auto-dismiss flash messages
document.querySelectorAll('[data-dismiss-after]').forEach((el) => {
  const delay = parseInt(el.dataset.dismissAfter || '3000', 10);
  setTimeout(() => el.remove(), delay);
});
