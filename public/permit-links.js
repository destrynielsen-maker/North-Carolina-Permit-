(() => {
"use strict";
function trusted(url,kind){
 try{
  var u=new URL(String(url||""));
  if(u.protocol!=="https:"||u.username||u.password)return "";
  var gis=["services.arcgis.com","gisport.nhcgov.com","meckgis.mecklenburgcountync.gov","gis.greensboro-nc.gov","webgis.durhamnc.gov","services1.arcgis.com","gisentapp01.highpointnc.gov","gis.harnett.org","gis.ashevillenc.gov"];
  if(kind==="gis"&&(gis.includes(u.hostname)||u.hostname==="gis.rowancountync.gov"&&
    /^\/arcgis\/rest\/services\/Public\/Building_Permits\/MapServer\/6(?:\/query)?$/.test(u.pathname)||
    u.hostname==="apps.alamance-nc.com"&&
    /^\/arcgis\/rest\/services\/BuildingInspections\/InspectionPermits\/FeatureServer\/0(?:\/query)?$/.test(u.pathname)))return u.href;
  if(kind==="report"&&u.hostname==="www.johnstonnc.gov"&&(
    u.pathname==="/insp/permit_by_apno.cfm"&&/^\d{5,9}$/.test(u.searchParams.get("PermitNum")||"")||
    u.pathname==="/insp/permitbydateonly.cfm"&&/^\d{4}-\d{2}-\d{2}$/.test(u.searchParams.get("PermitDate")||"")
  ))return u.href;
  if(kind==="report"&&u.hostname==="www.durhamnc.gov"&&/^\/Archive\/ViewFile\/Item\/\d+$/i.test(u.pathname))return u.href;
  if(kind==="report"&&u.hostname==="evolve-public.infovisionsoftware.com"&&u.pathname==="/leland/")return u.href;
  if(kind==="report"&&u.hostname==="ucinspect.unioncountync.gov"&&u.pathname==="/evolvepublic/")return u.href;
  if(kind==="report"&&u.hostname==="ci-burlington-nc.smartgovcommunity.com"&&u.pathname==="/Public/ReportsView")return u.href;
  if(kind==="report"&&u.hostname==="co-catawba-nc.smartgovcommunity.com"&&u.pathname==="/Public/ReportsView")return u.href;
  if(kind==="report"&&u.hostname==="www.onslowcountync.gov"&&
    /^\/DocumentCenter\/View\/\d+\/Weekly-(?:Permit-Issuance-Report|Contractor-Listing-for-Permits)$/.test(u.pathname))return u.href;
  if(kind==="report"&&u.hostname==="www.rowancountync.gov"&&
    /^\/DocumentCenter\/View\/\d+\/Monthly-Permit-Report---[A-Za-z]+-\d{4}-PDF$/.test(u.pathname))return u.href;
  if(kind==="report"&&u.hostname==="www.hollyspringsnc.gov"&&/^\/DocumentCenter\/View\/\d+$/.test(u.pathname))return u.href;
  if(kind==="permit"&&u.hostname==="cityview.hollyspringsnc.us"&&u.pathname==="/Portal/Permit/Status"&&
    /^\d+$/.test(u.searchParams.get("permitId")||""))return u.href;
  if(kind==="report"&&u.hostname==="services.ashevillenc.gov"&&u.pathname.toLowerCase()==="/citizenaccess/report/reportparameter.aspx"&&
    u.searchParams.get("reportID")==="43"&&u.searchParams.get("reportType")==="LINK_REPORT_LIST")return u.href;
  if(["twn-garner-nc.smartgovcommunity.com","co-henderson-nc.smartgovcommunity.com"].includes(u.hostname)&&(
    kind==="report"&&u.pathname==="/Public/ReportsView"||
    kind==="permit"&&/^\/PermittingPublic\/PermitLandingPagePublic\/Index\/[0-9a-f-]{36}$/i.test(u.pathname)
  ))return u.href;
  if(kind==="permit"&&u.hostname==="wakecountync-energovpub.tylerhost.net"&&
      u.pathname.toLowerCase()==="/apps/selfservice"&&/^#\/permit\/[0-9a-f-]{36}$/i.test(u.hash))return u.href;
  var civicAccessPaths={
    "citizenaccess.guilfordcountync.gov":"/energov_prod/selfservice/GuilfordCountyNC_Prod",
    "pittcountync-energovweb.tylerhost.net":"/apps/selfservice",
    "eplselfservice.pendercountync.gov":"/energovprod/selfservice",
    "cityofgreenvillenc-energovweb.tylerhost.net":"/apps/selfservice"
  };
  if(kind==="permit"&&u.pathname===civicAccessPaths[u.hostname]&&/^#\/permit\/[0-9a-f-]{36}$/i.test(u.hash))return u.href;
  if(kind==="permit"&&u.hostname==="bisched.greensboro-nc.gov"&&u.pathname==="/frmBuildingPermitView.aspx"&&u.searchParams.has("bldgPermitNumber"))return u.href;
 }catch(e){}
 return "";
}
function forRecord(p){
 const links=[];
 const add=(url,label,individual=false,note='')=>{
  const safe=PermitUI.safeExternalUrl(url);
  if(safe&&!links.some(link=>link.url===safe))links.push({url:safe,label,individual,note});
 };
 if(p.collection_mode==='historic_snapshot'){
  add('https://maps.mecklenburgcountync.gov/openmapping/data.html','Open official downloadable data',false,'Historic snapshot; the current permit status is not confirmed.');
  add('https://gis.mecklenburgcountync.gov/meck-accela/','Search official county permits',false,'Enter the permit number manually.');
  return links;
 }
 const number=String(p.permit_number||'');
 for(const candidate of [p.permit_detail_url,p.source_record_url]){
  const permit=trusted(candidate,'permit');
  if(!permit)continue;
  const u=new URL(permit);
  if(u.hostname!=='bisched.greensboro-nc.gov'||u.searchParams.get('bldgPermitNumber')===number)
   add(permit,'Open official record',true);
 }
 const gis=trusted(p.source_record_url,'gis');
 if(gis){
  const u=new URL(gis),where=u.searchParams.get('where')||'';
  const equality=/^[a-z_]\w*\s*=\s*(?:\d+|'(?:[^']|'')*')(?:\s+AND\s+[a-z_]\w*\s*=\s*(?:\d+|'(?:[^']|'')*'))*$/i;
  const identity=where.match(/\b(?:PermitNum|FullPermitNumber|Permit_?Number)\s*=\s*(?:'((?:[^']|'')*)'|(\d+))/i);
  const identityMatches=!identity||(identity[1]??identity[2]).replaceAll("''","'").trim()===number;
  if(!identityMatches){ /* Keep an unrelated record URL out of navigation. */ }
  else if(/\/query\/?$/i.test(u.pathname)&&equality.test(where.trim()))add(gis,'Open official record (GIS)',true);
  else add(gis,'Open official dataset',false,'Use the permit number to locate the record in this source.');
 }
 const report=trusted(p.source_record_url,'report');
 if(report){
  const u=new URL(report);
  if(u.hostname==='www.johnstonnc.gov'&&u.pathname==='/insp/permit_by_apno.cfm'){
   if(u.searchParams.get('PermitNum')===number)add(report,'Open official record',true);
  }
  else if(/ReportsView|evolvepublic|\/leland\//i.test(u.pathname))
   add(report,'Search official permit reports',false,'Enter permit '+number+' in the official search.');
  else add(report,'Open official report',false,'Find permit '+number+' in this report.');
 }
 const original=trusted(p.source_report_url,'report');
 if(original)add(original,'Open official report',false,'Find permit '+number+' in this report.');
 const source=PermitUI.safeExternalUrl(p.source_url);
 if(source){
  const u=new URL(source);
  const dataset=/\.(?:csv|json)$/i.test(u.pathname)||/\/(?:FeatureServer|MapServer)\/\d+\/?$/i.test(u.pathname);
  const search=/search|ReportsView|evolvepublic|\/leland\//i.test(u.href);
  add(source,dataset?'Open official dataset':search?'Search official permits':'Open official source',false,
   'This source may contain multiple records. Use permit '+number+' to locate this record.');
 }
 return links;
}
window.PermitLinks=Object.freeze({trusted,forRecord});
})();
