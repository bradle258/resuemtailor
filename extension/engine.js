/* Self-contained active-tab scanner. All suggested values require user review. */
function inspectOrFill(data, selections=null) {
  const norm=s=>String(s||"").toLowerCase().replace(/[^a-z0-9]+/g," ").trim();
  const sensitive=/autho[rz]i[sz]|sponsor|citizen|immigration|\bvisa\b|social security|\bssn\b|birth|disabil|veteran|gender|\brace\b|ethnic|religion|salary|compensation|pay expectation|criminal|background check|legal|attest|certify|signature|relocat|availability|start date|password|security|consent|agreement|verification|bank|credit card|passport|nationality|pronoun|captcha|terms of (use|service)|privacy policy|equal opportunity|voluntary self.identification/i;
  const aliases={
    first_name:["first name","given name","firstname","givenname","first","first name required"],
    last_name:["last name","family name","surname","lastname","familyname","last"],
    full_name:["full name","name","applicant name","your name"],
    email:["email","email address","e mail","emailaddress","contact email","work email"],
    phone:["phone","phone number","telephone","mobile phone","mobile number","contact phone","tel","phonenumber"],
    city:["city","current city","address level2","city name"],state:["state","province","state province","address level1"],
    country:["country","country name"],linkedin:["linkedin","linkedin url","linkedin profile","linkedin profile url","linked in"],
    github:["github","github url","github profile"],portfolio:["portfolio","portfolio url","personal website","website","website url","personal website url"],
    current_title:["current job title","current title","current position"]
  };
  const map=new Map();for(const [k,a] of Object.entries(aliases))for(const v of a)map.set(v,k);
  const p={...(data?.profile||{})};p.full_name=[p.first_name,p.last_name].filter(Boolean).join(" ");
  const answers=(data?.answers||[]).filter(a=>!sensitive.test(a.question));
  const concepts=[["why interested","what interests","what attracts","why do you want","why would you like","why join","why are you interested"],["tell us about yourself","describe yourself","introduce yourself"],["most challenging","biggest challenge","difficult project"],["leadership experience","led a team","team leadership"]];
  const stop=new Set("a an the you your what how why do does is are to for of in and us about this that please".split(" "));
  const words=s=>new Set(norm(s).split(" ").filter(x=>x.length>2&&!stop.has(x)));
  function similarity(a,b){const x=norm(a),y=norm(b);if(x===y)return 1;const group=concepts.find(g=>g.some(k=>x.includes(k))&&g.some(k=>y.includes(k)));if(group)return .76;let s=words(x),t=words(y);return Math.min(.85,[...s].filter(w=>t.has(w)).length/Math.max(1,s.size,t.size));}
  const fields=[...document.querySelectorAll("input,textarea,select")],found=[],selected=selections===null?null:new Map(selections.map(x=>[x.index,x]));
  let filled=0,skipped=0,files=0;
  for(let i=0;i<fields.length;i++){
    let f=fields[i],type=(f.type||"").toLowerCase();
    if(f.disabled||f.readOnly||!f.getClientRects().length||f.closest("[hidden], [aria-hidden=true]"))continue;
    if(type==="file"){files++;continue}
    if(!["text","email","tel","url","textarea","select-one","search","number"].includes(type))continue;
    let labels=[...(f.labels||[])].map(l=>l.textContent||"");
    let labelled=(f.getAttribute("aria-labelledby")||"").split(/\s+/).filter(Boolean).map(id=>document.getElementById(id)?.textContent||"");
    let visible=[...labels,...labelled,f.getAttribute("aria-label")].filter(Boolean).join(" ").trim();
    let candidates=[visible,f.getAttribute("autocomplete"),f.name,f.id,f.placeholder].filter(Boolean);
    if(!candidates.length||sensitive.test(candidates.join(" "))||/\b(?:submit|login|sign.in|search|coupon)\b/i.test(candidates.join(" "))){skipped++;continue}
    let valueNow=String(f.value||"").trim();
    if(valueNow&&!(type==="select-one"&&/^(select|choose|please select|--|select an option)/i.test(f.options?.[f.selectedIndex]?.text||"")))continue;
    const label=visible||candidates[0];let value="",reason="Manual entry";
    for(let c of candidates){let k=map.get(norm(c));if(k&&p[k]){value=String(p[k]);reason="Candidate profile";break}}
    if(!value&&visible){
      let scored=answers.map(a=>({a,s:similarity(visible,a.question)})).filter(x=>x.s>=.72).sort((a,b)=>b.s-a.s);
      if(scored.length&&(!scored[1]||scored[0].s-scored[1].s>=.12)){value=String(scored[0].a.answer);reason=scored[0].s===1?"Approved answer":"Similar question — verify";}
    }
    let options=type==="select-one"?[...f.options].filter(o=>!o.disabled&&!/^(select|choose|please select|--)/i.test(o.text.trim())&&o.value!=="").map(o=>({value:o.value,label:o.text})):null;
    if(options&&value){let opt=options.find(o=>norm(o.label)===norm(value)||norm(o.value)===norm(value));value=opt?.value||"";if(!value)reason="Select manually";}
    if(selected){
      let row=selected.get(i);if(!row||row.label!==label||row.type!==type)continue;
      value=String(row.value||"").trim();if(!value)continue;
      if(type==="select-one"&&!options.some(o=>o.value===value))continue;
      if(type!=="select-one"&&f.maxLength>=0&&value.length>f.maxLength)continue;
      let proto=type==="select-one"?HTMLSelectElement.prototype:type==="textarea"?HTMLTextAreaElement.prototype:HTMLInputElement.prototype;
      let setter=Object.getOwnPropertyDescriptor(proto,"value")?.set;
      if(setter)setter.call(f,value);else f.value=value;
      f.dispatchEvent(new Event("input",{bubbles:true}));f.dispatchEvent(new Event("change",{bubbles:true}));
      if(f.value===value)filled++;
    }else found.push({index:i,label,value,type,reason,options,maxLength:f.maxLength});
  }
  return selected?{filled,skipped,files}:{fields:found,skipped,files};
}
