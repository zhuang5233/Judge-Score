(() => {
  const choose = document.querySelector('#chooseAthletes');
  const file = choose.form.elements.file;
  choose.onclick = () => { file.value = ""; file.click(); };
  file.onchange = () => {
    if (file.files.length) choose.form.requestSubmit();
  };
  const dialog = document.querySelector('#athleteProfile');
  const form = dialog.querySelector('form');
  document.querySelector('.athletes tbody').onclick = event => {
    const button = event.target.closest('[data-person]');
    if (!button) return;
    for (const field of ['person','name','unit','sex','birth_year']) {
      form.elements[field].value = button.dataset[field];
    }
    form.querySelector('small').textContent = button.dataset.ages + ' · 同步更新所参加的 ' + button.dataset.count + ' 个小项';
    dialog.showModal();
  };
  document.querySelector('#cancelProfile').onclick = () => dialog.close();
})();
