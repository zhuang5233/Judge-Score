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

const staffRows=document.getElementById("meetingStaffRows");
if(staffRows){
 const total=document.querySelector('[name="people-TOTAL_FORMS"]');
 const add=document.getElementById("addMeetingPerson");
 const empty=document.getElementById("meetingStaffEmpty");
 function showDuty(row){
  const duty=row.querySelector('[data-duty]');
  const judge=row.querySelector('[name$="-category"]').value==="评分裁判";
  duty.hidden=judge;
  const input=duty.querySelector('input');
  input.disabled=judge;
  if(judge) input.value="";
 }
 for(const row of staffRows.children)showDuty(row);
 staffRows.addEventListener("change",event=>{
  if(event.target.matches('[name$="-category"]'))showDuty(event.target.closest(".meetingStaffRow"));
 });
 const refresh=()=>{empty.hidden=Boolean(staffRows.querySelector(".meetingStaffRow:not([hidden])"))};
 add.addEventListener("click",()=>{
  staffRows.insertAdjacentHTML("beforeend",document.getElementById("meetingStaffTemplate").innerHTML.replaceAll("__prefix__",total.value));
  total.value=String(Number(total.value)+1);
  staffRows.lastElementChild.classList.add("meetingStaffAdded");
  staffRows.lastElementChild.querySelector("select").focus();
  refresh();
 });
 staffRows.addEventListener("click",event=>{
  const button=event.target.closest("[data-remove-person]");
  if(!button)return;
  const row=button.closest(".meetingStaffRow");
  row.querySelector('[name$="-DELETE"]').value="on";
  add.focus();
  const hide=()=>{row.hidden=true;refresh()};
  if(matchMedia("(prefers-reduced-motion: reduce)").matches || !row.animate){hide();return}
  row.animate([{opacity:1,transform:"translateY(0)"},{opacity:0,transform:"translateY(-4px)"}],{duration:140,fill:"forwards"}).finished.then(hide);
 });
 refresh();
}
