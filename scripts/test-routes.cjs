// Lightweight route tests with a simulated DOM and API. Run from project root.
const vm = require("node:vm");
const assert = require("node:assert/strict");
const source = require("node:fs").readFileSync("web/app.js","utf8");
class Element {
  children = [];
  classList = {add(){}, remove(){}};
  append(...nodes){ this.children.push(...nodes); }
  prepend(...nodes){ this.children.unshift(...nodes); }
  replaceChildren(...nodes){ this.children = nodes; }
  setAttribute(){}
  addEventListener(){}
  close(){}
  get text(){return [this.textContent,...this.children.map(c=>c.text)].join(" ");}
}
async function visit(hash,user,expected,redirect,expired=false) {
  const nodes = {}, requests = [];
  const location = {hash, replace(value){this.hash=value;}};
  const context = {
    location, window:{addEventListener(){}}, File:class {}, setInterval(){}, setTimeout(){},
    document:{getElementById:id=>nodes[id]??=new Element(),createElement:()=>new Element()},
    fetch: async path=>{
      requests.push(path);
      const data = {
        "/api/settings":{title:"Weekbook"}, "/api/session":{csrf:"test",user:expired?null:user,refreshable:expired},
        "/api/refresh":{csrf:"test",user}, "/api/interns":[{id:1,full_name:"Alice",weeks:0,department:"Cloud"}],
        "/api/admin/requests":[], "/api/resources":[], "/api/admin/interns":[], "/api/admin/legacy":null, "/api/interns/1/weeks":[],
        "/api/interns/1/weeks?manage=1":[]
      };
      assert.ok(path in data,path);
      return {ok:true,status:200,json:async()=>data[path]};
    }
  };
  vm.runInNewContext(source,context);
  await new Promise(resolve=>setImmediate(resolve));
  assert.equal(location.hash,redirect??hash);
  if(expected) assert.match(nodes.main.text,expected);
  if (!user?.is_admin) assert.ok(!requests.some(p=>p.includes("/admin/")||(p.includes("manage=1") && p!=="/api/interns/"+user?.journal_id+"/weeks?manage=1")));
  if(expired) assert.ok(requests.includes("/api/refresh"));
  if(hash==="#interns") {
    const input=nodes.main.children.find(e=>e.className==="filters").children[0];
    input.value="missing";input.oninput();assert.match(nodes.main.text,/No matching/);
    input.value="cloud";input.oninput();assert.match(nodes.main.text,/Alice/);
  }
}
(async()=>{
  const admin={id:1,is_admin:true,full_name:"Operator"};
  await visit("",null,/Intern Login/);
  await visit("#interns",null,/Alice/);
  await visit("#intern/1",null,/Read-only mentor view/);
  await visit("#intern-login",null,/Username or email/);
  await visit("#register",null,/Confirm password/);
  for(const page of ["admin","manage/1","settings","exchange/1","profile"])
    await visit("#"+page,null,null,"#login");
  await visit("#admin",{is_admin:false},null,"#profile");
  await visit("#login",admin,null,"#admin");
  await visit("#admin",admin,/Manage interns/,undefined,true);
  await visit("#manage/1",admin,/Add week/);
  await visit("#intern/1",admin,/Read-only mentor view/);
  const intern={journal_id:1,full_name:"Alice"};
  await visit("#login",intern,null,"#manage/1");
  await visit("#manage/1",intern,/Add week/);
  await visit("#manage/2",intern,null,"#profile");
  await visit("#profile",intern,/GitHub username/);
  await visit("#resources",{mentor:true},/Share a resource/);
  await visit("#resources",intern,/Resource library/);
  await visit("#admin-login",null,/Admin Login/);
  await visit("#mentor-login",null,/Mentor Login/);
  console.log("23 route scenarios passed");
})().catch(error=>{console.error(error);process.exitCode=1;});
