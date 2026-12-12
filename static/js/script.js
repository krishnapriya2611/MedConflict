(() => {
  const menuButton = document.querySelector('.menu-toggle');
  const nav = document.querySelector('.nav-links');
  if (menuButton && nav) {
    menuButton.addEventListener('click', () => {
      const open = nav.classList.toggle('nav-open');
      menuButton.setAttribute('aria-expanded', String(open));
      menuButton.textContent = open ? '×' : '☰';
    });
  }

  const form = document.getElementById('medicine-form');
  if (!form) return;
  const list = document.getElementById('medicine-list');
  const addButton = document.getElementById('add-medicine');
  const count = document.getElementById('medicine-count');
  const error = document.getElementById('form-error');
  const maximum = 10;
  const rows = () => [...list.querySelectorAll('.medicine-row')];
  const inputs = () => rows().map(row => row.querySelector('input'));

  function refresh() {
    const current = rows();
    current.forEach((row, index) => {
      const input = row.querySelector('input');
      const label = row.querySelector('label');
      const remove = row.querySelector('.remove-medicine');
      input.id = `medicine-${index + 1}`;
      input.setAttribute('aria-label', `Medicine ${index + 1}`);
      if (label) label.htmlFor = input.id;
      row.querySelector('.row-number').textContent = String(index + 1).padStart(2, '0');
      remove.disabled = current.length <= 2;
      remove.setAttribute('aria-label', `Remove medicine ${index + 1}`);
    });
    count.textContent = `${current.length} ${current.length === 1 ? 'entry' : 'entries'}`;
    addButton.disabled = current.length >= maximum;
    addButton.textContent = current.length >= maximum ? 'Maximum of 10 entries reached' : '＋ Add another medicine';
  }
  function clearError() {
    error.textContent = '';
    inputs().forEach(input => input.classList.remove('input-error'));
  }
  addButton.addEventListener('click', () => {
    if (rows().length >= maximum) return;
    const row = document.createElement('div');
    row.className = 'medicine-row';
    row.innerHTML = '<label class="sr-only"></label><span class="row-number"></span><input name="medications" type="text" placeholder="Medicine name" autocomplete="off" required><button class="remove-medicine" type="button" aria-label="Remove medicine">×</button>';
    list.appendChild(row); refresh(); clearError(); row.querySelector('input').focus();
  });
  list.addEventListener('click', event => {
    const button = event.target.closest('.remove-medicine');
    if (!button || rows().length <= 2) return;
    const row = button.closest('.medicine-row');
    const focusTarget = row.nextElementSibling?.querySelector('input') || row.previousElementSibling?.querySelector('input');
    row.remove(); refresh(); clearError(); focusTarget?.focus();
  });
  list.addEventListener('input', event => { if (event.target.matches('input')) clearError(); });
  form.addEventListener('submit', event => {
    clearError();
    const values = inputs().map(input => input.value.trim());
    if (values.length < 2 || values.some(value => !value)) {
      event.preventDefault();
      error.textContent = 'Enter a medicine name in every field. At least two medicines are required.';
      inputs().forEach(input => { if (!input.value.trim()) input.classList.add('input-error'); });
      inputs().find(input => !input.value.trim())?.focus();
      return;
    }
    inputs().forEach(input => { input.value = input.value.trim().replace(/\s+/g, ' '); });
  });
  refresh();
})();
