import React, {useState} from "react";

export function ClipDirectory({event, directory, disabled, onChange}) {
  const [editing, edit] = useState(false);
  const [draft, setDraft] = useState("");
  const [pending, setPending] = useState(false);
  const [error, setError] = useState("");

  async function apply(picker) {
    setPending(true);
    setError("");
    try {
      const res = await fetch("/scoring-replay/command?" + new URLSearchParams({event}), {
        method: "POST",
        headers: {"Content-Type":"application/json"},
        body: JSON.stringify(picker ? {op:"choose-directory"} : {op:"set-directory", path:draft.trim()}),
      });
      const result = await res.json();
      if (!res.ok) throw Error(result.error || "修改失败，请重试");
      if (!result.cancelled) {
        onChange(result.saveDirectory);
        edit(false);
      }
    } catch (e) {
      setError(e.message);
    } finally {
      setPending(false);
    }
  }

  return <div className="clipDirectory">
    <div><strong>录像保存地址</strong> <span>{directory}</span>{" "}
      {!editing && <button type="button" disabled={disabled} onClick={()=>{
        setDraft(directory);setError("");edit(true);
      }}>修改地址</button>}
    </div>
    {editing && <form onSubmit={e=>{e.preventDefault();void apply(false)}}>
      <input aria-label="新录像保存地址" autoFocus value={draft} onChange={e=>setDraft(e.target.value)}
        placeholder="输入已有文件夹的完整路径" disabled={pending}/>
      <button type="button" disabled={pending || disabled} onClick={()=>apply(true)}>选择文件夹…</button>
      <button disabled={pending || disabled || !draft.trim()}>应用地址</button>
      <button type="button" disabled={pending} onClick={()=>edit(false)}>取消</button>
      {error && <span role="alert">{error}</span>}
    </form>}
  </div>;
}
