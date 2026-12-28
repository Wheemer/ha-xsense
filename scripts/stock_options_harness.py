"""Stock Home Assistant options dialog fixture shared by browser regressions."""

import re


def instrument_frontend_app(source: str) -> str:
    """Expose the pinned frontend's runtime, failing before browser navigation."""
    bootstrap = re.search(r"var n=r\((\d+)\);n=await n;", source)
    if bootstrap is None:
        raise ValueError("Unsupported frontend bootstrap in stock options fixture")
    # The test fixture supports both Core 2026.12.2's frontend and the updated
    # UI-test dependency. These are compiled test entry points, not production APIs.
    entrypoints = {
        "89018": ([94582, 65350], 99415),
        "24860": ([70763, 16749], 19361),
    }
    if bootstrap[1] not in entrypoints:
        raise ValueError(f"Unsupported frontend entry point: {bootstrap[1]}")
    chunks, module = entrypoints[bootstrap[1]]
    prefix = (f"window.testFrontendRequire=r;window.testOptionsFlow="
              f"{{chunks:{chunks},module:{module}}};")
    result = source[:bootstrap.start()] + prefix + source[bootstrap.start():]
    return result.replace("var n=o[e]={exports:{}};return a[e].call",
                          "if(!a[e])throw Error('Missing frontend module '+e);var n=o[e]={exports:{}};return a[e].call")

OPEN_OPTIONS_DIALOG = r"""data => Promise.race([(async () => {
          window.dialogFixtureStage='load chunks';
          const req=window.testFrontendRequire;
          const fixture=window.testOptionsFlow;
          await Promise.all(fixture.chunks.map(id=>req.e(id)));
          window.dialogFixtureStage='load options module';
          const showOptions=req(fixture.module).Q;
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
          document.body.addEventListener('context-request',event=>{
            const values={hassApi:{callApi:hass.callApi,callWS:hass.callWS},
              hassInternationalization:{localize:hass.localize,language:hass.language,
                locale:hass.locale,loadBackendTranslation:hass.loadBackendTranslation,
                loadFragmentTranslation:hass.loadFragmentTranslation},
              hassConnection:{connected:true,connection:hass.connection},
              hassUi:{narrow:false},hassConfig:{config:hass.config,auth:{}},
              states:hass.states,entities:hass.entities,devices:hass.devices,
              localize:hass.localize,locale:hass.locale,config:hass.config,
              user:hass.user,narrowViewport:false};
            if(Object.hasOwn(values,event.context)){
              event.stopPropagation();event.callback(values[event.context],()=>{});
            }
          });
          if(data.stale){
            for(const key of Object.keys(dictionary))delete dictionary[key];
            backendResources=oldResources;
            window.dialogFixtureStage='load stale translations';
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
        })(),new Promise((_,reject)=>setTimeout(()=>reject(Error(
          'Stock options fixture timed out: '+window.dialogFixtureStage)),15000))])"""
