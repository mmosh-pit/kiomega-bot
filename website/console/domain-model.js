/* Prototype permission rules. Production MUST re-evaluate authority server-side. */
(function(root){
 const attrs=['Wisdom','Instructions','Skills','Automations','Tools','Vibes'];
 function canEdit(ally,role){return !!(ally && ((ally.id==='kimega'&&role==='steward')||(ally.owned&&['member','builder','steward'].includes(role))||(ally.delegated&&role==='steward')));}
 function canCreate(role){return ['member','builder','steward'].includes(role);}
 function maskPublic(mask){return {name:mask.name,...(mask.linkVisibility==='public'?{envoyLabel:mask.envoyLabel}:{} )};}
 function validateWork(type,parent,items){if(type==='Initiative')return !parent;if(type==='Activity')return items.some(x=>x.id===parent&&x.type==='Initiative');if(type==='Action')return items.some(x=>x.id===parent&&x.type==='Activity');return false;}
 function canEditWork(item,role){return role==='steward'||(item.owned&&canCreate(role));}
 const api={attrs,canEdit,canCreate,maskPublic,validateWork,canEditWork};
 if(typeof module!=='undefined'&&module.exports)module.exports=api;else root.DomainModel=api;
})(typeof window!=='undefined'?window:globalThis);
