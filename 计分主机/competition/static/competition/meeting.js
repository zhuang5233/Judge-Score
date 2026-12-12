const rows=document.getElementById('kickerRows');
if(rows){
 const total=document.querySelector('[name="kickers-TOTAL_FORMS"]');
 document.getElementById('addKicker').addEventListener('click',()=>{
  const index=Number(total.value);
  rows.insertAdjacentHTML('beforeend',document.getElementById('kickerTemplate').innerHTML.replaceAll('__prefix__',String(index)));
  total.value=String(index+1);
  rows.lastElementChild.querySelector('input').focus();
 });
 rows.addEventListener('click',event=>{
  const button=event.target.closest('[data-remove-kicker]');if(!button)return;
  const row=button.closest('tr');row.querySelector('[name$="-DELETE"]').value='on';row.hidden=true;
 });
}
const kind=document.querySelector('[name=kind]'),copy=document.querySelector('[name=copy]');
if(kind&&copy){
 const filter=()=>{for(const option of copy.options)option.hidden=Boolean(option.value&&option.dataset.kind!==kind.value);if(copy.selectedOptions[0].hidden)copy.value=''};
 kind.addEventListener('change',filter);filter();
}
