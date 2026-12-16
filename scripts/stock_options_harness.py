"""Stock Home Assistant options dialog fixture shared by browser regressions."""

OPEN_OPTIONS_DIALOG = r"""async data => {
          const req=window.testFrontendRequire;
          await Promise.all([req.e(94582),req.e(65350)]);
          const showOptions=req(99415).Q;
          const flatten=(object,prefix,out={})=>{
            for(const [key,value] of Object.entries(object)){
              if(value && typeof value==='object')flatten(value,`${prefix}.${key}`,out);
              else out[`${prefix}.${key}`]=value;
            }return out;
          };
          const dictionary=flatten(data.translations,'component.xsense');
          if(data.rpc)for(const key of Object.keys(dictionary))delete dictionary[key];
          let backendResources={...dictionary};
          const oldResources={...dictionary};
          for(const key of Object.keys(oldResources))if(key.includes('.backup'))delete oldResources[key];
          let optionRequests=0;
          const hass={language:data.language,locale:{language:data.language},states:{},entities:{},devices:{},
            user:{is_admin:true},config:{components:['xsense','config'],time_zone:'UTC'},
            localize:key=>dictionary[key]||'',
            loadFragmentTranslation:async()=>{},
            callApi:async(method,path,body)=>{
              if(data.rpc)return window.coreCommand({operation:'api',method,path,body});
              if(path==='config/config_entries/options/flow')return structuredClone(data.payload.menu);
              if(path.startsWith('config/config_entries/options/flow/') && body?.next_step_id==='backup')return structuredClone(data.payload.backup);
              throw Error('Unexpected API '+path);
            },callWS:async request=>{
              if(data.rpc){
                if(request.type==='frontend/get_translations' && request.category==='options')optionRequests++;
                return window.coreCommand({operation:'ws',message:request});
              }
              if(request.type==='frontend/get_translations'){
                if(request.category==='options'){optionRequests++;return {resources:backendResources};}
                return {resources:{}};
              }return {};
            }};
          const shell=document.createElement('home-assistant');
          shell.hass=hass;
          shell._updateResources=async(language,resources)=>{Object.assign(dictionary,resources);return hass.localize;};
          hass.loadBackendTranslation=(category,domain)=>shell._loadHassTranslations(data.language,category,domain);
          if(data.stale){
            for(const key of Object.keys(dictionary))delete dictionary[key];
            backendResources=oldResources;
            await hass.loadBackendTranslation('options','xsense');
            backendResources=flatten(data.translations,'component.xsense');
            shell._refetchCachedHassTranslations(true,false);
          }
          window.optionRequestCount=()=>optionRequests;
          document.body.addEventListener('show-dialog',async event=>{
            try{
              const detail=event.detail;
              await detail.dialogImport();
              const dialog=document.createElement(detail.dialogTag);
              dialog.hass=hass;document.body.append(dialog);
              await dialog.showDialog(detail.dialogParams);
            }catch(error){window.dialogError=error.stack;}
          });
          window.fixtureHass=hass;
          window.openOptions=entry_id=>showOptions(document.body,{entry_id,domain:'xsense',title:'X-Sense account'});
          window.coreReconnected=()=>shell._refetchCachedHassTranslations(true,false);
          if(!data.noAutoOpen)window.openOptions('fixture');
          return 'Opened stock options dialog';
        }"""
