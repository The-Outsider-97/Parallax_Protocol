import test from 'node:test';
import assert from 'node:assert/strict';
import {canAdd,cost,pendingRecord,receiptMatches} from '../app/web/client/logic.js';
const id='a'.repeat(32), mid='b'.repeat(32), token='c'.repeat(64);
const a={kind:'audit',target:'A2',destination:null};
const command={path:'/competitions/'+mid+'/step',body:{request_id:id,revision:0,observation_token:token,actions:[a]}};
test('retry validation and receipt binding',()=>{assert.deepEqual(pendingRecord(command),command);assert.throws(()=>pendingRecord({...command,path:'//other'}));assert.throws(()=>pendingRecord({...command,body:{...command.body,observation_token:'bad'}}));assert.throws(()=>pendingRecord({...command,body:{...command.body,actions:[{...a,hidden:true}]}}));const receipt={request_id:id,match_id:mid,operation:'step',revision:1,status:'active'};assert.equal(receiptMatches(command,receipt),true);for(const patch of [{request_id:mid},{match_id:id},{revision:2},{status:'canceled'},{operation:'create'},{extra:true}])assert.equal(receiptMatches(command,{...receipt,...patch}),false);});
test('create and cancel contracts',()=>{const create={path:'/competitions',body:{request_id:id,mode:'PvS',scenario_id:'kappa-02'}};assert.deepEqual(pendingRecord(create),create);assert.equal(receiptMatches(create,{request_id:id,match_id:mid,operation:'create',revision:0,status:'active'}),true);const cancel={path:'/competitions/'+mid+'/cancel',body:{request_id:id,revision:5}};assert.deepEqual(pendingRecord(cancel),cancel);assert.equal(receiptMatches(cancel,{request_id:id,match_id:mid,operation:'cancel',revision:6,status:'canceled'}),true);assert.throws(()=>pendingRecord({...cancel,body:{...cancel.body,actions:[],observation_token:token}}));});
test('draft respects server-provided intents, slots and budget',()=>{const b={...a,target:'B1'};const h={observation:{slots:2,resources:{energy:0,bandwidth:9,credits:0}},legal_actions:[a,b],operation_costs:{audit:{energy:0,bandwidth:5,credits:0}}};assert.equal(canAdd(h,[],a),true);assert.deepEqual(cost(h,[a]),{energy:0,bandwidth:5,credits:0});assert.equal(canAdd(h,[a],b),false);assert.equal(canAdd(h,[a],a),false);assert.equal(canAdd(h,[],{...a,target:'C4'}),false);});

import {ApiError,request} from '../app/web/client/api.js';
test('explicit controller rejections release command recovery, ambiguous failures do not',async()=>{
  const original=globalThis.fetch;
  try {
    for(const [status,code,definitive] of [[503,'pp_controller_dependency_missing',true],[502,'pp_controller_execution',true],[502,'pp_controller_protocol',true],[504,'pp_controller_timeout',true],[503,'pp_forecast_busy',false],[503,'dependency_missing',false],[500,'error',false],[401,'unauthorized',false]]){
      globalThis.fetch=async()=>new Response(JSON.stringify({ok:false,error:{code,message:'Request rejected'}}),{status,headers:{'Content-Type':'application/json'}});
      await assert.rejects(request('/competitions',{}),e=>e instanceof ApiError&&e.definitive===definitive);
    }
    globalThis.fetch=async()=>{throw new TypeError('Connection lost');};
    await assert.rejects(request('/competitions',{}),e=>!(e instanceof ApiError));
  } finally {globalThis.fetch=original;}
});
