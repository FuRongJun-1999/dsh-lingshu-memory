//! 已签发账户的版本、回执和逐次审阅。
use super::*;
use std::sync::Mutex;
pub(super) const SELECT: &str = "r.id,r.scope,r.identity,r.run,e.entry,e.version,e.folded,e.seq";
pub(super) struct RecordRow {
    rid: String,
    scope: String,
    ident: String,
    run: Option<String>,
    pub entry: V,
    pub version: String,
    pub folded: String,
    pub seq: i64,
}
impl RecordRow {
    pub(super) fn from(r: &Row) -> rusqlite::Result<Self> {
        Ok(Self {
            rid: r.get(0)?,
            scope: r.get(1)?,
            ident: r.get(2)?,
            run: r.get(3)?,
            entry: V::String(r.get(4)?),
            version: r.get(5)?,
            folded: r.get(6)?,
            seq: r.get(7)?,
        })
    }
    pub(super) fn identity(&self) -> Result<V> {
        let id = strict_json(self.ident.as_bytes())?;
        check(
            id["id"] == self.rid && id["scope"] == self.scope && id["run"] == json!(self.run),
            "integrity",
        )?;
        Ok(id)
    }
}
fn commit(rid: &V, e: &V, version: &str, duplicate: bool) -> V {
    json!({"id":rid,"version":version,"action":e["action"],"at":e["at"],"committed_state":e["status"],"duplicate":duplicate})
}
pub(super) fn snapshot(t: &Transaction) -> Result<(String, i64)> {
    let high =
        t.db.query_row("SELECT coalesce(max(seq),0) FROM revisions", [], |r| {
            r.get::<_, i64>(0)
        })
        .db()?;
    let states = query(
        &t.db,
        "SELECT ticket,state,finished FROM imports ORDER BY ticket",
        [],
        |r| {
            Ok((
                r.get::<_, String>(0)?,
                r.get::<_, String>(1)?,
                r.get::<_, Option<String>>(2)?,
            ))
        },
    )?;
    let a = t.actor;
    Ok((
        digest(&json!([
            a.account, a.subject, a.session, a.stamp, high, states
        ])),
        high,
    ))
}
pub struct Records {
    pub(crate) home: PathBuf,
    pub actor: Reader,
    pub(super) cache: Mutex<search::Cache>,
}
impl Records {
    pub fn open(home: &Path, account: &str, subject: &str, session: &str) -> Result<Self> {
        check(!home.as_os_str().is_empty(), "home")?;
        let p = access::load_policy(home, true)?;
        Ok(Self {
            home: home.into(),
            actor: Reader::bind(&p, account, subject, session)?,
            cache: Mutex::default(),
        })
    }
    pub(crate) fn run<T>(
        &self,
        writing: bool,
        body: impl FnOnce(&mut Transaction) -> Result<T>,
    ) -> Result<T> {
        transaction(&self.home, &self.actor, writing, false, body)
    }
    pub fn snapshot(&self) -> Result<String> {
        self.run(false, |t| Ok(snapshot(t)?.0))
    }
    pub fn capabilities(&self) -> Result<V> {
        self.run(false, |t| {
            let mut scopes = json!({});
            for scope in self.actor.scopes(&t.policy)? {
                let mut rights = vec![];
                if t.markdown {
                    for r in access::ACTIONS {
                        if self.actor.allowed(&t.policy, &scope, r)? {
                            rights.push(r)
                        }
                    }
                }
                scopes[scope] = json!(rights);
            }
            Ok(json!({"scopes":scopes,"markdown":t.markdown}))
        })
    }
    pub fn scopes(&self) -> Result<V> {
        Ok(self.capabilities()?["scopes"].take())
    }
    pub fn submit(&self, action: &str, data: &V) -> Result<V> {
        model::validate_request(action, data)?;
        let scope = string(&data["scope"])?;
        let a = &self.actor;
        let request = digest(&json!([a.account, a.subject, a.session, data["token"]]));
        let fingerprint = digest(&json!([action, data]));
        self.run(true,|t|{
            check(a.allowed(&t.policy,scope,model::right(action)?)?,"access")?;
            let sql=format!("SELECT {SELECT},a.fingerprint FROM receipts a JOIN revisions e ON e.version=a.version JOIN records r ON r.id=e.id WHERE a.request=?");
            if let Some((row,proof))=one(&t.db,&sql,[&request],|r|Ok((RecordRow::from(r)?,r.get::<_,String>(8)?)))?{
                check(fingerprint==proof,"token_conflict")?;
                let ident=row.identity()?;
                t.current(string(&ident["id"])?,true,Some(scope))?;
                let event=t.checked(&row,&ident,false)?;
                return Ok(commit(&ident["id"],&event,&row.version,true))
            }
            let (ident,previous)=if action=="add"{
                let mut ident=json!({"id":format!("rec-{request}"),"account":a.account,"origin":"recorded","scope":scope,"part":data["part"],"audience":a.audience(&t.policy,scope)?});
                if a.operator.is_some(){ident["subject"]=a.subject.clone().into()}
                check(a.available(&t.policy,&ident)?,"unavailable")?;
                (ident,V::Null)
            }else{
                let (ident,event,version)=t.current(string(&data["id"])?,false,Some(scope))?;
                check(data["expected"]==version,"stale_snapshot")?;
                (ident,event)
            };
            let (event,version)=t.append(&ident,action,data,chrono::Utc::now().fixed_offset(),&previous,None)?;
            t.db.execute("INSERT INTO receipts VALUES(?,?,?)",params![request,fingerprint,version]).db()?;
            Ok(commit(&ident["id"],&event,&version,false))
        })
    }
    pub fn original(&self, rid: &str, scope: Option<&str>) -> Result<(V, Vec<u8>)> {
        check(key(rid), "identifier")?;
        self.run(false,|t|{
            let (id,_,head)=t.current(rid,false,scope)?;
            check(id["origin"]=="legacy","unavailable")?;
            let inline=t.db.query_row("SELECT original FROM records WHERE id=?",[rid],|r|r.get::<_,Option<Vec<u8>>>(0)).db()?;
            let raw=t.docs.source(t.home,t.markdown,&id,inline)?;
            Ok((json!({"id":rid,"version":head,"old_id":id["old_id"],"source":id["source"],"legacy":id["legacy"],"verification":"unverified","use":"reference_only"}),raw))
        })
    }
    pub fn get(&self, rid: &str, version: Option<&str>, scope: Option<&str>) -> Result<V> {
        check(key(rid) && version.is_none_or(key), "identifier")?;
        self.run(false,|t|{
            let (mut id,mut entry,head)=t.current(rid,false,scope)?;
            let wanted=version.unwrap_or(&head);
            if wanted!=head{
                let row=one(&t.db,&format!("SELECT {SELECT} FROM revisions e JOIN records r ON e.id=r.id WHERE e.id=? AND e.version=?"),params![rid,wanted],RecordRow::from)?.ok_or("unavailable")?;
                id=row.identity()?;
                entry=t.checked(&row,&id,false)?;
            }
            let mut result=model::present(&id,&entry,wanted,true)?;
            result["current"]=(wanted==head).into();
            if wanted!=head{result["use"]="reference_only".into()}
            Ok(result)
        })
    }
    pub fn history(
        &self,
        rid: &str,
        limit: usize,
        before: Option<&str>,
        scope: Option<&str>,
    ) -> Result<V> {
        check(
            key(rid) && (1..=100).contains(&limit) && before.is_none_or(key),
            "arguments",
        )?;
        self.run(false,|t|{
            let (id,_,head)=t.current(rid,false,scope)?;
            let mut expected=V::String(head.clone());
            let mut items=vec![];
            let mut skip=before;
            let mut ceiling=i64::MAX;
            loop{
                let page=query(&t.db,&format!("SELECT {SELECT} FROM revisions e JOIN records r ON e.id=r.id WHERE e.id=? AND e.seq<? ORDER BY e.seq DESC LIMIT 100"),params![rid,ceiling],RecordRow::from)?;
                if page.is_empty(){break}
                for row in page{
                    ceiling=row.seq;
                    check(expected==row.version,"integrity")?;
                    let event=t.checked(&row,&id,false)?;
                    expected=event["previous"].clone();
                    if let Some(prior)=skip{
                        if prior==row.version{skip=None}
                        continue
                    }
                    let mut item=pick(&event,&["actor","at","action","review","reason"]);
                    if event.get("operator").is_some(){
                        item["subject"]=id["subject"].clone();
                        item=merge(item,pick(&event,&["operator","operator_kind"]));
                    }
                    items.push(merge(item,json!({"version":row.version,"current":row.version==head,"verification":event["status"]})));
                    if items.len()==limit{return Ok(V::Array(items))}
                }
            }
            check(expected.is_null()&&skip.is_none(),"unavailable")?;
            Ok(V::Array(items))
        })
    }
}
