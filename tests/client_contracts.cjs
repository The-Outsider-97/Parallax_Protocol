"use strict";

// Pure production-client contract tests. No browser, fake engine or network.
// Node loads the exact served source; boot() is disabled without a document.
function verifyContracts(source) {
  const {pendingRecord,receiptMatches,saved} = new Function(
    "sessionStorage", source + "\nreturn {pendingRecord,receiptMatches,saved};"
  )({getItem: name => ({empty:"",broken:"{",valid:"null"})[name] ?? null});
  const id="a".repeat(32),mid="b".repeat(32),token="c".repeat(64),path="/matches/"+mid;
  const commands=[
    [{path:"/matches",method:"POST",body:{request_id:id,scenario_id:"kappa-01"}},{operation:"create",revision:0,phase:"planning",outcome:"active",committed:false,deleted:false}],
    [{path:path+"/commit",method:"POST",body:{request_id:id,revision:0,observation_token:token,actions:[]}},{operation:"commit",revision:1,phase:"planning",outcome:"active",committed:true,deleted:false}],
    [{path:path+"/resolve",method:"POST",body:{request_id:id,revision:1}},{operation:"resolve",revision:2,phase:"review",outcome:"active",committed:false,deleted:false}],
    [{path:path+"/resolve",method:"POST",body:{request_id:id,revision:1}},{operation:"resolve",revision:2,phase:"terminal",outcome:"collapse",committed:false,deleted:false}],
    [{path:path+"/advance",method:"POST",body:{request_id:id,revision:2}},{operation:"advance",revision:3,phase:"planning",outcome:"active",committed:false,deleted:false}],
    [{path,method:"DELETE",body:{request_id:id,revision:3,confirm:true}},{operation:"delete",revision:4,phase:"planning",outcome:"active",committed:false,deleted:true}]
  ];
  let checks=0;
  function check(condition,message) {
    checks++;
    if (!condition) throw new Error(message);
  }
  function rejects(fn,message) {
    let rejected=false;
    try { fn(); } catch (_) { rejected=true; }
    check(rejected,message);
  }
  for(const [cmd,raw] of commands){
    const receipt={request_id:id,match_id:mid,...raw};
    check(pendingRecord(cmd)===cmd,"valid command");
    check(receiptMatches(cmd,receipt),"valid receipt");
    for(const patch of [{request_id:mid},{operation:"bad"},{revision:receipt.revision+1},{phase:"invalid"},{outcome:"invalid"},{committed:!receipt.committed},{deleted:!receipt.deleted},{extra:true},{match_id:"bad"}])
      check(!receiptMatches(cmd,{...receipt,...patch}),"invalid receipt "+JSON.stringify(patch));
  }
  for(const bad of [
    {...commands[2][0],path:[commands[2][0].path]},
    {...commands[2][0],extra:true},
    {...commands[2][0],body:{request_id:id,revision:2**53}},
    {...commands[1][0],body:{...commands[1][0].body,actions:[null]}},
    {...commands[1][0],body:{...commands[1][0].body,actions:[{kind:"audit",target:42}]}},
    {...commands[0][0],body:{request_id:id,scenario_id:""}},[],false
  ]) rejects(()=>pendingRecord(bad),"reject malformed command "+JSON.stringify(bad));
  check(pendingRecord(null)===null,"null empty retry");
  check(saved("missing")===null,"missing storage key");
  check(saved("valid")===null,"stored null");
  rejects(()=>saved("empty"),"empty string must not silently erase uncertain command");
  rejects(()=>saved("broken"),"invalid stored JSON must fail");
  // A syntactically valid but wrong lifecycle is still a bad receipt.
  const [cmd,raw]=commands[2];
  check(!receiptMatches(cmd,{request_id:id,match_id:mid,...raw,phase:"planning"}),"resolve cannot return planning");
  check(!receiptMatches(cmd,{request_id:id,match_id:mid,...raw,phase:"terminal"}),"terminal requires terminal outcome");
  check(!receiptMatches(cmd,{request_id:id,match_id:id,...raw}),"receipt must bind target match");
  return checks;
}

if (typeof require !== "undefined") {
  const fs = require("node:fs");
  const path = require("node:path");
  const source = fs.readFileSync(path.join(__dirname,"..","app","web","api-console.js"),"utf8");
  console.log(verifyContracts(source)+" client-contract assertions passed");
}
