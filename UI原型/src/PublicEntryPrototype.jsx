import React, {useEffect, useRef, useState} from "react";
import {createRoot} from "react-dom/client";
import {
  ArrowLeft, ArrowRight, CaretRight, Check, CheckCircle, PaperPlaneTilt, Plus,
  MagnifyingGlass, PencilSimple, UsersThree, Users, User, ListChecks, ClipboardText, X,
} from "@phosphor-icons/react";
import brand from "../../计分主机/competition/static/competition/brand/yiwei-logo.png";
import "../../计分主机/competition/static/competition/fis-theme.css";
import "./public-entry-prototype.css";

const owner = "吉林代表队";
const partner = "黑龙江代表队";
const eventName = "全国青少年空中技巧赛";
const competitions = {
  individual: {name: "个人自选动作比赛", detail: "从本队报名名单按轮填报动作和台号。", steps: "动作申报", icon: User},
  mixed: {name: "混合团体比赛", detail: "确认正选与联合组队邀请，再填报各轮动作。", steps: "队伍报名 · 动作申报", icon: UsersThree},
  pair: {name: "双人同步比赛", detail: "确认左、右侧搭档，再填报组合动作。", steps: "队伍报名 · 动作申报", icon: Users},
};
function readCompetition() {
  const match = new URLSearchParams(location.search).get("match");
  return Object.hasOwn(competitions, match) ? match : null;
}
function competitionLink(match) {
  const url = new URL(location.href);
  if (match) url.searchParams.set("match", match);
  else url.searchParams.delete("match");
  return url.href;
}
const athletes = [
  {id: "07", name: "梁晴", sex: "女", unit: owner},
  {id: "12", name: "陈宇", sex: "男", unit: owner},
  {id: "18", name: "徐宁", sex: "女", unit: owner},
  {id: "21", name: "程越", sex: "男", unit: owner},
  {id: "26", name: "周航", sex: "男", unit: partner},
  {id: "31", name: "林遥", sex: "女", unit: partner},
  {id: "34", name: "孙诚", sex: "男", unit: partner, occupied: true},
];
const slotLabels = {one: "正选 1", two: "正选 2", three: "正选 3", left: "左侧", right: "右侧",
  reserveM: "男子替补", reserveF: "女子替补", reserve: "替补"};
const projects = {
  mixed: {slots: ["one", "two", "three"], reserves: ["reserveF", "reserveM"],
    rule: "3 名正选，男女均须有，至少 1 名来自报队单位。"},
  pair: {slots: ["left", "right"], reserves: ["reserve"],
    rule: "2 名同单位、同性别正选，分别设为左、右侧。"},
};
const local = id => ({id, status: "confirmed"});
const starts = {mixed: {slots: {one: local("07"), two: local("12")}, official: false},
  pair: {slots: {left: local("07"), right: local("18")}, official: false}};
const byId = id => athletes.find(athlete => athlete.id === id);
const motions = [
  {code: "bL", dd: "2.050"},
  {code: "bFF", dd: "3.150"},
  {code: "bFdF", dd: "3.525"},
];

function Badge({tone = "", children}) {
  return <span className={"tag "+tone}>{children}</span>;
}

function Sheet({title, children, close}) {
  const dialog = useRef(null);
  useEffect(() => {
    const element = dialog.current;
    element.showModal();
    return () => element.close();
  }, []);
  return <dialog ref={dialog} className="sheet" aria-label={title}
    onCancel={event => { event.preventDefault(); close(); }}
    onClick={event => { if(event.target===event.currentTarget) close(); }}>
    <div className="sheet-inner">
      <header className="sheet-head"><h2>{title}</h2><button className="iconbtn" aria-label="关闭" onClick={close}><X size={20}/></button></header>
      {children}
    </div>
  </dialog>;
}

function PickMember({kind, slot, slots, onChoose, onRemove, close}) {
  const [search, setSearch] = useState("");
  const [unit, setUnit] = useState(owner);
  const selected = Object.entries(slots).filter(([key]) => key!==slot).map(([, entry]) => entry.id);
  const pairSex = kind==="pair" ? byId(slots[slot==="left" ? "right" : "left"]?.id)?.sex : undefined;
  const sex = slot==="reserveM" ? "男" : slot==="reserveF" ? "女" : pairSex;
  const matching = athletes.filter(a => a.unit===unit && (!sex || a.sex===sex) &&
    (a.name+a.id+a.unit).includes(search.trim()));
  return <Sheet title={"选择"+slotLabels[slot]} close={close}>
    <p className="muted">从赛事报名名单选择。姓名、单位和号码自动带入。</p>
    <label className="search"><MagnifyingGlass size={20}/><input type="search" aria-label="搜索报名运动员" value={search} onChange={e=>setSearch(e.target.value)} placeholder="搜索姓名或号码布"/></label>
    {kind==="mixed" && <div className="segments" aria-label="运动员单位">
      {[owner,partner].map(name=><button key={name} aria-pressed={unit===name} onClick={()=>setUnit(name)}>{name===owner?"本单位":"其他单位"}</button>)}
    </div>}
    <div className="pick-list">
      {matching.map(a=>{
        const occupied=a.occupied||selected.includes(a.id);
        return <button className="pick-row" key={a.id} disabled={occupied} onClick={()=>onChoose(a)}>
          <span className="bib">{a.id}</span>
          <span className="row-name"><strong>{a.name}</strong><small>{a.sex} · {a.unit}</small></span>
          {occupied ? <Badge>{a.occupied?"已在其他队伍":"已选入本队"}</Badge> : <CaretRight size={19} aria-hidden="true"/>}
        </button>;
      })}
      {!matching.length && <p className="empty">没有匹配的运动员。可以修改搜索内容。</p>}
    </div>
    {slots[slot] && <button className="outline" onClick={onRemove}>移除当前队员</button>}
  </Sheet>;
}

function Submission({item, round, existing, save, close}) {
  const [code, setCode] = useState(existing?.code ?? "bFF");
  const [ramp, setRamp] = useState(existing?.ramp ?? "2");
  const [right, setRight] = useState(existing?.right ?? "3");
  const motion = motions.find(entry=>entry.code===code);
  return <Sheet title="填写动作" close={close}>
    <div className="form-person"><strong>{item.name}</strong><small>{item.unit} · {round}</small></div>
    <form className="motion-form" onSubmit={e=>{e.preventDefault();save({code,ramp,right,dd:motion.dd});}}>
      <label>动作代码<select value={code} onChange={e=>setCode(e.target.value)}>
        {motions.map(move=><option key={move.code} value={move.code}>{move.code}</option>)}
      </select></label>
      <div className="auto-dd"><span>难度系数 DD</span><strong>{motion.dd}</strong></div>
      <div className={item.pair?"ramps paired":"ramps"}>
        <label>{item.pair?"左侧台号":"台号"}<select value={ramp} onChange={e=>setRamp(e.target.value)}>{["1","2","3","4"].map(value=><option key={value}>{value}</option>)}</select></label>
        {item.pair && <label>右侧台号<select value={right} onChange={e=>setRight(e.target.value)}>{["1","2","3","4"].map(value=><option key={value}>{value}</option>)}</select></label>}
      </div>
      <button className="primary full" type="submit">提交动作 <Check size={19}/></button>
    </form>
  </Sheet>;
}

function App() {
  const [match, setMatch] = useState(readCompetition);
  const [view, setView] = useState(() => readCompetition()==="individual" ? "motions" : "roster");
  const [side, setSide] = useState("owner");
  const [teams, setTeams] = useState(starts);
  const [sheet, setSheet] = useState(null);
  const [round, setRound] = useState("第一轮");
  const [submissions, setSubmissions] = useState({});
  const [notice, setNotice] = useState("");
  const timers = useRef([]);
  useEffect(()=>()=>timers.current.forEach(clearTimeout),[]);
  const kind = match==="pair" ? "pair" : "mixed";
  const competition = competitions[match];
  const project = projects[kind];
  const team = teams[kind];
  const official = team.official;
  const filled = project.slots.map(slot=>team.slots[slot]).filter(Boolean);
  const pending = Object.entries(teams.mixed.slots).filter(([,m])=>m.status==="waiting");
  const ownMembers = filled.some(member=>byId(member.id).unit===owner);
  const mixedSexes = new Set(filled.map(member=>byId(member.id).sex)).size===2;
  const ruleError = kind==="mixed" && filled.length===3 && (!ownMembers || !mixedSexes) ? project.rule : "";
  const pickedMembers = Object.values(team.slots);
  const valid = filled.length===project.slots.length && pickedMembers.every(m=>m.status==="confirmed") && !ruleError;
  const activeUnit = side==="owner"?owner:partner;
  const tabs = [
    {key:"roster",label:"队伍报名",icon:UsersThree},
    {key:"invites",label:"待确认",icon:ListChecks},
    {key:"motions",label:"动作申报",icon:ClipboardText},
  ].filter(tab=>tab.key==="motions" || (tab.key==="roster" && match!=="individual") || match==="mixed");
  function changeView(next) {
    setView(next); setNotice("");
    window.scrollTo({top:0});
  }
  function setCompetition(next) {
    setMatch(next);
    setSide("owner");
    setSheet(null);
    setRound("第一轮");
    changeView(next==="individual"?"motions":"roster");
  }
  function openCompetition(event, next) {
    if(event.ctrlKey || event.metaKey || event.shiftKey || event.altKey || event.button!==0) return;
    event.preventDefault();
    history.pushState(null,"",competitionLink(next));
    setCompetition(next);
  }
  useEffect(()=>{
    const back = () => setCompetition(readCompetition());
    window.addEventListener("popstate",back);
    return () => window.removeEventListener("popstate",back);
  },[]);
  function updateSlot(projectKey, slot, member) {
    setTeams(value=>{
      const next={...value[projectKey],slots:{...value[projectKey].slots},official:false};
      if(member) next.slots[slot]=member;
      else delete next.slots[slot];
      return {...value,[projectKey]:next};
    });
  }
  function memberChosen(athlete) {
    if(athlete.unit!==owner) {
      setSheet({invite:athlete,slot:sheet.slot});
    } else {
      updateSlot(kind,sheet.slot,local(athlete.id));
      setSheet(null);
      setNotice("");
    }
  }
  function submitTeam() {
    setTeams(value=>({...value,[kind]:{...value[kind],official:true}}));
    setNotice("组队已通过示例校验，可进入动作申报。");
  }
  function moveKey(item) {
    return match+"/"+round+"/"+item.id;
  }
  function saveAction(item, data) {
    const key=moveKey(item);
    const submitted={...data,status:"cloud"};
    setSubmissions(value=>({...value,[key]:submitted}));
    setSheet(null);
    timers.current.push(setTimeout(()=>{
      setSubmissions(value=>value[key]===submitted?{...value,[key]:{...submitted,status:"received"}}:value);
    },1200));
  }

  const motionItems=match==="individual" ? athletes.filter(a=>a.unit===activeUnit) :
    !match || !official || side!=="owner" ? [] :
    kind==="mixed" ? project.slots.map(slot=>byId(team.slots[slot].id)) :
    [{id:"pair",unit:owner,pair:true,name:project.slots.map(slot=>byId(team.slots[slot].id).name).join(" / ")}];
  const received=motionItems.filter(item=>submissions[moveKey(item)]?.status==="received").length;
  const mixedInvitations=Object.entries(teams.mixed.slots).filter(([,member])=>byId(member.id).unit===partner);

  return <div className="entry-app">
    <header className="top">
      <div className="wrap top-row">
        {match ? <a className="back-event" href={competitionLink(null)} onClick={e=>openCompetition(e,null)}>
          <ArrowLeft size={18}/> 赛事入口
        </a> : <img src={brand} alt="YIWEI 一苇" className="brand"/>}
        {match==="mixed" && <label className="demo-role"><span>演示身份</span>
          <select aria-label="切换演示身份" value={side} onChange={e=>{ const next=e.target.value;setSide(next);changeView(next==="partner"?"invites":"roster"); }}>
            <option value="owner">吉林领队</option><option value="partner">黑龙江领队</option>
          </select>
        </label>}
      </div>
    </header>
    <section className="event-banner">
      <div className="wrap event-head">
        <div className="event-context"><p className="event-series">{competition ? eventName : "自由式滑雪 · 空中技巧"}</p>
          <h1>{competition ? competition.name : eventName}</h1></div>
        {competition && <div className="event-unit"><span>当前单位</span><strong>{activeUnit}</strong></div>}
      </div>
    </section>
    {competition && tabs.length>1 && <nav className="tabs" aria-label="报名与动作申报">
      <div className="wrap tab-row">{tabs.map(({key,label,icon:Icon})=>
        <button key={key} aria-current={view===key?"page":undefined} onClick={()=>changeView(key)}>
          <Icon size={19}/>{label}{key==="invites" && pending.length>0 && <span className="tab-count">{pending.length}</span>}
        </button>)}</div>
    </nav>}
    <main className="wrap main" id="main">
      {!match && <section className="view" key="event">
        <div className="section-head"><div><h2>比赛入口</h2><p>选择本次要办理的比赛。</p></div></div>
        <div className="competition-links">
          {Object.entries(competitions).map(([key,{name,detail,steps,icon:Icon}])=>
            <a key={key} className="surface competition-link" href={competitionLink(key)} onClick={e=>openCompetition(e,key)}>
              <span className="competition-icon"><Icon size={23}/></span>
              <span className="competition-details"><strong>{name}</strong><small>{detail}</small><span className="competition-steps">{steps}</span></span>
              <CaretRight size={20}/>
            </a>)}
        </div>
      </section>}
      {match && view==="roster" && side==="owner" && <section className="view" key={"roster-"+match}>
        <div className="section-head"><div><h2>队伍报名</h2><p>从已报名运动员中组成参赛队。</p></div><Badge tone="blue">报名库已同步</Badge></div>
        <div className="workspace-grid">
          <div className="surface roster" key={kind}>
            <div className="surface-head"><div><h3>{kind==="mixed"?"混团正选名单":"双人位置安排"}</h3><p>报队单位 <strong>{owner}</strong></p></div>
              <Badge tone={official?"green":filled.length===project.slots.length?"amber":"blue"}>{official?"已成队":filled.length+" / "+project.slots.length+" 名正选"}</Badge></div>
            <div className="members">{project.slots.map(slot=>{
              const member=team.slots[slot], athlete=member?byId(member.id):null;
              return <div className="member" key={slot}>
                <div className="member-slot">{slotLabels[slot]}</div>
                {athlete ? <><span className="bib">{athlete.id}</span><div className="row-name"><strong>{athlete.name}</strong>
                  <small>{athlete.sex} · {athlete.unit}</small>
                  {athlete.unit!==owner && <Badge tone={member.status==="waiting"?"amber":member.status==="rejected"?"red":"green"}>
                    {member.status==="waiting"?"待对方确认":member.status==="rejected"?"对方已拒绝":"对方已确认"}
                  </Badge>}</div>
                  {!official && <button className="outline compact" aria-label={"更换"+slotLabels[slot]} onClick={()=>setSheet({slot})}>更换</button>}</>
                : <button className="add-member" onClick={()=>setSheet({slot})}><Plus size={19}/> 选择队员</button>}
              </div>;
            })}</div>
            {!official && <details className="reserves"><summary>替补（选填）</summary>
              {project.reserves.map(slot=><div className="reserve-row" key={slot}><span>{slotLabels[slot]}</span>
                <button className="outline" onClick={()=>setSheet({slot})}>{team.slots[slot]?byId(team.slots[slot].id).name+" · 更换":"选择替补"}</button>
              </div>)}
            </details>}
            {ruleError && <p className="inline-error" role="alert">{ruleError}</p>}
            {notice && <p className="inline-success" role="status"><CheckCircle size={19}/>{notice}</p>}
            <div className="action-band">
              <span>{official?"成员和位置已确认":valid?"名单可以提交":pending.length && kind==="mixed"?"等对方确认后可提交":"补齐队员后可提交"}</span>
              {official ? <button className="primary" onClick={()=>changeView("motions")}>去申报动作 <ArrowRight size={19}/></button>
                : <button className="primary" disabled={!valid} onClick={submitTeam}>提交组队 <ArrowRight size={19}/></button>}
            </div>
          </div>
          <aside className="insight"><div className="insight-head"><UsersThree size={23}/><h3>本场组队规则</h3></div>
            <p>{project.rule}</p>
            {kind==="mixed" ? <><p>每单位最多报 2 队，其中跨单位队最多 1 支。</p>
              <div className="rule-rule"><strong>联合报名</strong><p>发起方选人，对方单位确认受邀队员，发起方再提交组队。个人的实际单位随队员保留。</p></div></>
              : <p>每单位每性别最多报 2 对。报名后按左、右侧进入同一组合申报。</p>}
          </aside>
        </div>
      </section>}
      {match==="mixed" && view==="roster" && side==="partner" && <section className="view surface empty-card"><h2>本单位报名</h2>
        <p>如收到联合组队邀请，可以在「待确认」中查看并处理。</p><button className="primary" onClick={()=>changeView("invites")}>查看待确认 <ArrowRight size={19}/></button></section>}
      {match==="mixed" && view==="invites" && <section className="view" key="invites">
        <div className="section-head"><div><h2>{side==="owner"?"发出的组队邀请":"收到的组队邀请"}</h2><p>{side==="owner"?"确认后回到队伍报名提交名单。":"核对本单位受邀队员与所在位置。"}</p></div></div>
        {mixedInvitations.length===0 ? <div className="surface empty-card"><ListChecks size={30}/><h3>暂无组队邀请</h3>
          <p>混合团体跨单位选人后，邀请会出现在这里。</p></div>:
          mixedInvitations.map(([slot, member])=>{
            const a=byId(member.id);
            return <article className="surface invite-card" key={slot}>
              <div className="surface-head"><div><h3>混合团体 · 联合组队</h3><p>报队单位 {owner}</p></div>
                <Badge tone={member.status==="waiting"?"amber":member.status==="confirmed"?"green":"red"}>
                  {member.status==="waiting"?"待确认":member.status==="confirmed"?"已同意":"已拒绝"}</Badge></div>
              <div className="invite-athlete"><span className="bib">{a.id}</span><div className="row-name"><strong>{a.name}</strong><small>{a.unit} · {slotLabels[slot]}</small></div></div>
              {member.status==="waiting" && side==="partner" && <div className="invite-actions">
                <button className="outline" onClick={()=>updateSlot("mixed",slot,{...member,status:"rejected"})}>拒绝邀请</button>
                <button className="primary" onClick={()=>updateSlot("mixed",slot,{...member,status:"confirmed"})}>同意组队 <Check size={19}/></button>
              </div>}
              {member.status==="confirmed" && <p className="invite-note">等待发起领队提交正式队伍名单。</p>}
            </article>;
          })}
      </section>}
      {match && view==="motions" && <section className="view" key={"motions-"+match}>
        <div className="section-head"><div><h2>动作申报</h2><p>按轮选择动作和台号。</p></div></div>
        <div className="surface roster">
          <div className="surface-head motion-head"><label>申报轮次<select value={round} onChange={e=>setRound(e.target.value)}><option>第一轮</option><option>第二轮</option></select></label>
            <Badge tone="blue">现场已接收 {received} / {motionItems.length}</Badge></div>
          {motionItems.length===0 ? <div className="empty-card"><h3>正式组队后可以申报</h3><button className="outline" onClick={()=>changeView("roster")}>查看队伍报名</button></div> :
            motionItems.map(item=>{
              const saved=submissions[moveKey(item)];
              return <div className="member motion-row" key={item.id}><span className="bib">{item.pair ? <UsersThree size={18}/> : item.id}</span>
                <div className="row-name"><strong>{item.name}</strong><small>{item.unit}</small>
                  {saved && <small>{saved.code+" · DD "+saved.dd+" · "+(item.pair?saved.ramp+" / "+saved.right:saved.ramp)+" 号台"}</small>}
                  <Badge tone={saved?.status==="received"?"green":saved?"amber":""}>{saved?.status==="received"?"现场已接收":saved?"云端已收 · 等待同步":"待申报"}</Badge></div>
                <button className="outline compact" aria-label={(saved?"修改":"填写")+item.name+"的动作"} onClick={()=>setSheet({item})}>{saved?"修改":"填写"}<PencilSimple size={17}/></button>
              </div>;
            })}
        </div>
      </section>}
    </main>
    <footer className="wrap demo-caption">交互原型 · 示例名单及同步回执</footer>
    {sheet?.slot && !sheet.invite && <PickMember kind={kind} slot={sheet.slot} slots={team.slots} close={()=>setSheet(null)} onChoose={memberChosen}
      onRemove={()=>{updateSlot(kind,sheet.slot,null);setSheet(null);}}/>}
    {sheet?.invite && <Sheet title="确认发出组队邀请" close={()=>setSheet(null)}>
      <div className="form-person"><strong>{sheet.invite.name}</strong><small>{sheet.invite.unit} · 号码 {sheet.invite.id}</small></div>
      <p className="muted">邀请担任本队{slotLabels[sheet.slot]}。对方领队确认后可提交组队。</p>
      <button className="primary full" onClick={()=>{updateSlot(kind,sheet.slot,{id:sheet.invite.id,status:"waiting"});setSheet(null);setNotice("");}}>
        发出组队邀请 <PaperPlaneTilt size={19}/>
      </button>
    </Sheet>}
    {sheet?.item && <Submission item={sheet.item} round={round} existing={submissions[moveKey(sheet.item)]} close={()=>setSheet(null)} save={value=>saveAction(sheet.item,value)}/>}
  </div>;
}
createRoot(document.getElementById("root")).render(<App/>);
