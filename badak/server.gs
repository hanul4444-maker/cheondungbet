// 바닥벳 서버: 비밀번호 확인, 종목 저장, 가격 확인
var NAVER='https://polling.finance.naver.com/api/realtime?query=SERVICE_ITEM:';
var TZ='Asia/Seoul', DAYS=90, MAXFAIL=10;
var P=function(){return PropertiesService.getScriptProperties()};

function doGet(){return out({ok:true,app:'badak'})}
function doPost(e){
  var r;
  try{var q=JSON.parse(e.postData.contents);r=route(q.f,q.v,q.t)}catch(x){r={error:x.message==='busy'?'busy':'server'}}
  return out(r);
}
function out(o){return ContentService.createTextOutput(JSON.stringify(o)).setMimeType(ContentService.MimeType.JSON)}

function route(f,v,t){
  if(f==='state')return {set:!!P().getProperty('HASH')};
  if(f==='setup')return setPassword(v);
  if(f==='login')return login(v);
  if(!check(t))return {error:'login'};
  if(f==='get')return data(false);
  if(f==='refresh')return data(true);
  if(f==='save')return save(v);
  if(f==='remove')return locked(function(){P().deleteProperty('s_'+code(v));return data(false)});
  return {error:'server'};
}

function hex(b){return b.map(function(x){return ((x+256)%256+256).toString(16).slice(1)}).join('')}
function hash(pw,salt){
  var h=salt+pw;
  for(var i=0;i<500;i++)h=hex(Utilities.computeDigest(Utilities.DigestAlgorithm.SHA_256,h+salt,Utilities.Charset.UTF_8));
  return h;
}
function sign(exp){return hex(Utilities.computeHmacSha256Signature(String(exp),P().getProperty('SECRET')||''))}
function token(){var exp=Date.now()+DAYS*864e5;return {token:exp+'.'+sign(exp)}}
function check(t){
  var a=String(t||'').split('.');
  return a.length===2&&Number(a[0])>Date.now()&&!!P().getProperty('SECRET')&&a[1]===sign(a[0]);
}
// 비밀번호는 처음 한 번만 화면에서 정한다. 다시 정하려면 스크립트 속성의 HASH를 지운다
function setPassword(pw){
  return locked(function(){
    if(P().getProperty('HASH'))return {error:'already'};
    if(typeof pw!=='string'||pw.length<6)return {error:'short'};
    var salt=Utilities.getUuid();
    P().setProperties({SALT:salt,HASH:hash(pw,salt),SECRET:Utilities.getUuid()+Utilities.getUuid()});
    return token();
  });
}
function login(pw){
  return locked(function(){
    var h=P().getProperty('HASH'),c=CacheService.getScriptCache(),n=Number(c.get('fail')||0);
    if(!h)return {error:'setup'};
    if(n>=MAXFAIL)return {error:'many'};
    if(typeof pw!=='string'||hash(pw,P().getProperty('SALT'))!==h){c.put('fail',String(n+1),600);return {error:'wrong'}}
    c.remove('fail');return token();
  });
}
function locked(fn){
  var l=LockService.getScriptLock();
  if(!l.tryLock(20000))throw new Error('busy');
  try{return fn()}finally{l.releaseLock()}
}

function code(v){var c=String(v).toUpperCase();if(!/^\d[0-9A-Z]{5}$/.test(c))throw new Error('code');return c}
function stocks(){
  var all=P().getProperties();
  return Object.keys(all).filter(function(k){return k.indexOf('s_')===0}).map(function(k){return JSON.parse(all[k])});
}
function now(fmt){return Utilities.formatDate(new Date(),TZ,fmt||'yyyy-MM-dd HH:mm')}

// 50종목씩 묶어 조회
function fetchPrices(codes){
  var got={};
  for(var i=0;i<codes.length;i+=50){
    try{
      var res=UrlFetchApp.fetch(NAVER+codes.slice(i,i+50).join(','),{muteHttpExceptions:true,headers:{'User-Agent':'Mozilla/5.0'}});
      JSON.parse(res.getContentText('EUC-KR')).result.areas.forEach(function(a){(a.datas||[]).forEach(function(d){got[d.cd]=d})});
    }catch(x){console.warn('조회 실패: '+x.message)}
  }
  return got;
}
function apply(s,d,today,at){
  if(!d||!d.nv)return s; // 조회 실패: 지난 값 유지
  if(d.ms==='OPEN')s.openDate=today;
  s.hits=s.hits||{};
  if(today>=s.added){
    // 저가는 오늘 장이 열린 날에만 인정
    var seen=(s.openDate===today&&d.lv)?Math.min(d.nv,d.lv):d.nv;
    s.levels.forEach(function(p){if(seen<=p&&!s.hits[p])s.hits[p]=today});
  }
  s.price=d.nv;s.at=at;
  return s;
}
function update(){
  var got=fetchPrices(stocks().map(function(s){return s.code})),today=now('yyyy-MM-dd'),at=now();
  locked(function(){
    var put={};
    stocks().forEach(function(s){if(got[s.code])put['s_'+s.code]=JSON.stringify(apply(s,got[s.code],today,at))});
    put.AT=at;put.MISSING=String(stocks().filter(function(s){return !got[s.code]}).length);
    P().setProperties(put);
  });
}
function data(force){
  var c=CacheService.getScriptCache();
  if(force||!c.get('fresh')){
    if(stocks().length){update();c.put('fresh','1',120)}
  }
  return {stocks:stocks(),at:P().getProperty('AT'),missing:Number(P().getProperty('MISSING')||0)};
}
function save(v){
  var c=code(v.code),name=String(v.name).slice(0,40);
  var levels=(v.levels||[]).map(Number).filter(function(p,i,a){return Number.isInteger(p)&&p>0&&a.indexOf(p)===i}).sort(function(a,b){return b-a}).slice(0,5);
  if(!levels.length)return {error:'price'};
  var got=fetchPrices([c]);
  if(!got[c])return {error:'nostock'};
  return locked(function(){
    var old=JSON.parse(P().getProperty('s_'+c)||'null')||{},hits={};
    levels.forEach(function(p){if(old.hits&&old.hits[p])hits[p]=old.hits[p]});
    // 특정 조건(20일선 등)은 글자 그대로 저장하고, 도달 판단은 화면이 일봉으로 한다
    var cond=String(v.cond===undefined?old.cond||'':v.cond).slice(0,100);
    var s={name:name,code:c,levels:levels,added:now('yyyy-MM-dd'),hits:hits,price:old.price,at:old.at,openDate:old.openDate,cond:cond};
    P().setProperty('s_'+c,JSON.stringify(apply(s,got[c],s.added,now())));
    return {had:!!old.code,ok:true,cond:cond};
  });
}

// 평일 09:00~15:59에만 확인
function tick(){
  var d=Number(now('u')),h=Number(now('H'));
  if(d<=5&&h>=9&&h<16&&stocks().length)update();
}
// 처음 한 번 편집기에서 실행: 권한 허용 + 10분 자동 확인 등록
function install(){
  ScriptApp.getProjectTriggers().forEach(function(t){ScriptApp.deleteTrigger(t)});
  ScriptApp.newTrigger('tick').timeBased().everyMinutes(10).create();
  var got=fetchPrices(['064400']);
  console.log('가격 조회 시험: '+(got['064400']?got['064400'].nv:'실패'));
}
