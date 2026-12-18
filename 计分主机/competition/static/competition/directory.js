(() => {
  const one = s => document.querySelector(s);
  const all = s => [...document.querySelectorAll(s)];
  for(const button of all('[data-close]')) button.onclick=()=>button.closest('dialog').close();
  for(const button of all('[data-confirm]')) button.onclick=()=>confirm(button.dataset.confirm);
  const groupList=one('#groupList');
  if(groupList){
    function sort(row,other){
      if(!other || row===other) return;
      const rows=[...groupList.children];
      const target=rows.indexOf(other);
      rows.splice(rows.indexOf(row),1);
      rows.splice(target,0,row);
      const form=one('#sortGroups');
      form.querySelectorAll('[name=order]').forEach(node=>node.remove());
      for(const item of rows) form.append(Object.assign(document.createElement('input'),{type:'hidden',name:'order',value:item.elements.old.value}));
      form.requestSubmit();
    }
    let moving;
    for(const row of groupList.children){
      row.ondragstart=()=>moving=row;
      row.ondragend=()=>moving=null;
      row.ondragover=e=>e.preventDefault();
      row.ondrop=e=>{e.preventDefault();if(moving)sort(moving,row)};
      for(const button of row.querySelectorAll('[data-shift]')){
        button.onclick=()=>sort(row,button.dataset.shift==='1'?row.nextElementSibling:row.previousElementSibling);
      }
      row.elements.name.onchange=()=>row.requestSubmit(row.querySelector('[name=op]'));
      row.querySelector('[data-drop]').onclick=()=>{
        const dialog=one('#dropGroup');
        dialog.querySelector('[name=old]').value=row.elements.old.value;
        dialog.querySelector('h2').textContent='删除 '+row.elements.old.value;
        for(const opt of dialog.querySelectorAll('option')) opt.disabled=opt.value===row.elements.old.value;
        dialog.showModal();
      };
    }
  }
  if(one('#copyPanel')){
    one('[name=source]').onchange=e=>{
      one('#copyPanel').disabled=!e.target.value;
      one('#savePanel').disabled=Boolean(e.target.value);
    };
  }
  if(one('#teamEdit')){
    const teams=JSON.parse(one('#teamData').textContent);
    const dialog=one('#teamEdit'),form=dialog.querySelector('form');
    function open(team){
      form.reset();
      form.elements.team.value=team.number;
      form.elements.number.value=team.pending?'':team.number;
      form.elements.number.placeholder=team.pending?'待编号码布':'抽签后生成';
      form.elements.owner.value=team.owner;
      if(form.elements.team_name) form.elements.team_name.value=team.team_name;
      for(const field of all('[data-slot]')){
        for(const option of field.options) option.disabled=option.dataset.used==='1'&&!Object.values(team.slots).includes(option.value);
        if(team.slots[field.name]) field.value=team.slots[field.name];
      }
      dialog.showModal();
    }
    one('#newTeam').onclick=()=>open({number:'',owner:'',team_name:'',slots:{}});
    for(const btn of all('[data-edit-team]')) btn.onclick=()=>open(teams[btn.dataset.editTeam]);
  }
  if(!one('#filters'))return;
  const rows=all('tr[data-key]');
  const selectAll=one('#selectAll'),state=one('[data-filter=joined]');
  const search=one('#filters input');
  const filters=all('#filters select');
  function filter(){
    const term=search.value.trim().toLowerCase();
    let count=0;
    for(const row of rows){
      const d=row.dataset;
      row.hidden=![d.name,d.unit,d.bib].some(v=>v.toLowerCase().includes(term)) || filters.some(el=>{
        const field=el.dataset.filter;
        if(!el.value)return false;
        if(field==='items')return !d.items.split(' ').includes(el.value);
        if(field==='joined' && el.value==='1')return d.joined!=='1';
        return (field==='age' && !d.age?'不设组别':d[field])!==el.value;
      });
      if(!row.hidden)count++;
      row.querySelector('input').checked=false;
    }
    selectAll.checked=false;
    selectAll.indeterminate=false;
    one('#matchCount').textContent=count+' 人';
    if(state){
      one('#pick').hidden=state.value==='0';
      one('[value=join]').hidden=state.value==='1';
      one('[value=leave]').hidden=state.value==='0';
    }
  }
  if(state){
    const age=one('[data-filter=age]'),sex=one('[data-filter=sex]');
    const defaults=[age.value,sex.value];
    function toggle(){
      [age.value,sex.value]=state.value==='1'?['','']:defaults;
      filter();
    }
    state.onchange=toggle;
    one('#pick').onclick=()=>{state.value='0';toggle()};
    toggle();
  }
  one('#filters').oninput=filter;
  one('#resetFilter').onclick=()=>{search.value='';for(const el of filters)if(el!==state)el.value='';filter()};
  selectAll.onchange=()=>{
    for(const row of rows)row.querySelector('input').checked=!row.hidden&&selectAll.checked;
  };
  one('#members').onchange=e=>{
    if(e.target===selectAll)return;
    const count=all('[name=keys]:checked').length;
    selectAll.checked=count>0&&count===rows.filter(row=>!row.hidden).length;
    selectAll.indeterminate=count>0&&!selectAll.checked;
  };
  filter();
  if(!one('#personEdit'))return;
  const dialog=one('#personEdit'),form=dialog.querySelector('form');
  one('#newPerson').onclick=()=>{form.reset();form.elements.key.value='';dialog.showModal()};
  for(const btn of all('[data-edit]'))btn.onclick=()=>{
    const d=btn.closest('tr').dataset;
    for(const name of ['key','bib','name','sex','birth_year','unit','age'])form.elements[name].value=d[name];
    dialog.showModal();
  };
  const file=one('#importPool').form.elements.file;
  one('#importPool').onclick=()=>{file.value='';file.click()};
  file.onchange=()=>{if(file.files.length) file.form.requestSubmit()};
  one('#bibStart').onclick=()=>{
    const dialog=one('#numberDialog'),form=dialog.querySelector('form');
    form.querySelectorAll('[name=keys]').forEach(n=>n.remove());
    const chosen=all('[name=keys]:checked');
    for(const item of chosen)form.append(Object.assign(document.createElement('input'),{type:'hidden',name:'keys',value:item.value}));
    dialog.querySelector('h2').textContent=chosen.length?'补编所选 '+chosen.length+' 人的空号':'编排全库空缺号码布';
    dialog.showModal();
  };
})();
