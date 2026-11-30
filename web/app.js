(() => {
  "use strict";
  const pages = [["agent","smart_toy","Добавить модели"],["models","deployed_code","Модели"],["excluded","block","Исключённые"],["logs","terminal","Журнал"],["settings","tune","Настройки"]];
  let data={providers:[],credentials:[],models:[],categories:[],excluded:[],suggestions:[],assistant_models:[],agent_models:[],logs:[],errors:[],local_model:null}, current="agent", api=null, seq=0, pending={}, renderedFingerprint="", renderedPage="", pendingRender=false, assistantDraft=null, assistantBusy=false, localModelBusy=false, chatMessages=[], chatImages=[], agentProgress=null, ratingProgress="";
  const $=s=>document.querySelector(s);
  const esc=v=>String(v??"").replace(/[&<>"']/g,c=>({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));
  const req=(action,payload={})=>new Promise((resolve,reject)=>{if(!api)return reject(Error("Нет соединения с Python."));const id="r"+Date.now()+"-"+(++seq);pending[id]={resolve,reject};api.request(id,action,JSON.stringify(payload));});
  function notify(text,error=false){const t=$("#toast");t.textContent=text;t.classList.toggle("error",error);t.classList.add("visible");setTimeout(()=>t.classList.remove("visible"),3000);}
  function isProgressNotice(text){return /refreshprogress|benchmarkprogress|обновлени[ея].*рейтинг|загружено.*строк/i.test(String(text||""));}
  function handleNotice(level,message){if(isProgressNotice(message)){ratingProgress=String(message);const target=$("#rating-progress-inline")||$("#agent-progress");if(target)target.textContent=ratingProgress;return;}notify(message,level==="ERROR");}
  async function act(action,payload={}){try{const r=await req(action,payload);const applyActions=new Set(["save_settings","create_provider","update_provider","delete_provider","create_credential","create_azure_credential","replace_key","update_credential","delete_credential","discover","discover_key","check_credential","add_manual_model","update_source","restore_source","merge_models","split_source","rename_model","add_alias","resolve_match","delete_category","rename_category","create_category","update_model","set_model_tool_support","refresh_ratings"]);if(typeof r==="string"&&r)notify(r);else if(action==="check_credential"&&r?.status)notify(r.status);else if(action==="discover"&&Object.values(r||{}).some(x=>x?.manual_required))notify("Azure: укажите deployment ID вручную.");else if(applyActions.has(action)&&["Работает","running"].includes(data.server?.state))notify("Изменения сохранены. Перезапустите Proxy для применения.");await refresh();return r;}catch(e){notify(e.message||"Операция не выполнена.",true);throw e;}}
  const btn=(action,label,id="",extra="")=>"<button class='btn' data-action='"+esc(action)+"' data-id='"+esc(id)+"' "+extra+">"+esc(label)+"</button>";
  const header=(title,sub,action="")=>"<header class='page-header'><div><h1>"+esc(title)+"</h1><p>"+esc(sub)+"</p></div>"+action+"</header>";
  const options=(items,selected="")=>items.map(x=>"<option value='"+esc(x[0])+"' "+(x[0]===selected?"selected":"")+">"+esc(x[1])+"</option>").join("");
  const modelLabel=m=>{const sources=(m.sources||[]).map(s=>[s.provider_name,s.credential_name,s.model_id].filter(Boolean).join(" / ")).join(", ");return sources?m.name+" — "+sources:m.name;};
  const badge=s=>"<span class='badge "+(["running","active","Работает"].includes(s)?"good":(["error","Остановлен","excluded"].includes(s)?"bad":"warn"))+"'>"+esc(s||"—")+"</span>";
  function activeSources(m){return(m.sources||[]).filter(s=>s.status==="active"&&s.enabled&&!s.excluded);}
  function score(m){return m.rating&&m.rating.score!=null?Number(m.rating.score).toFixed(1).replace(/\.0$/,""):"—";}
  function views(){
    const models=[...data.models];
    const sources=data.models.flatMap(m=>(m.sources||[]).map(s=>({m,s}))).filter(x=>x.s.status!=="inactive");
    const nav=pages.map(p=>"<button data-page='"+p[0]+"' class='"+(current===p[0]?"active":"")+"'><span class='icon'>"+p[1]+"</span>"+p[2]+"</button>").join("");
    let body="";
    if(current==="models"){
      const sorted=models;
      const catalogRows=sorted.map(m=>{const r=m.rating||{},sub=(data.categories.find(c=>c.id===m.primary_category_id)||{}).name||"—",status=r.status||"Не оценена",creator=m.creator||m.provider_name||m.sources?.[0]?.provider_name||"Без провайдера",sourcesList=(m.sources||[]).map(s=>"<div class='model-source'><span class='model-tree-mark'>└─</span><span>"+esc(s.provider_name||"Источник")+"</span><code>"+esc(s.model_id||"—")+"</code><span class='hint'>"+esc(s.status||"—")+"</span></div>").join("");return "<details class='model-entry' data-model='"+esc(m.id)+"'><summary><span class='model-name-block'><strong>"+esc(m.name)+"</strong><span class='hint'>"+esc(creator)+" · "+esc(sub)+" · "+esc(status)+"</span></span><span class='model-score'>"+score(m)+"</span></summary><div class='model-detail'><div><span class='hint'>Base ID</span><code>"+esc(m.base_model_id||m.base_id||m.id)+"</code></div>"+(sourcesList||"<p class='hint'>Источники не подключены.</p>")+"</div></details>";}).join("");
      const statusRows=(data.benchmark_status||[]).map(s=>"<div class='credential'><strong>"+esc(s.source_id)+"</strong><span>"+esc(s.status||"не обновлялся")+"</span><span class='hint'>"+esc(s.last_success_at||s.error_text||s.reason||"Ожидает обновления")+"</span></div>").join("");
      const suggestions=(data.benchmark_mappings||[]).map(s=>"<div class='credential'><strong>"+esc(s.upstream_model_id)+"</strong><span>Предложено: "+esc((data.models.find(m=>m.id===s.logical_model_id)||{}).name||"не определена")+" · "+Math.round(Number(s.confidence||0)*100)+"%</span><span class='hint'>"+esc(s.method||"автоматическое предположение")+"</span>"+btn("confirm_benchmark_mapping","Подтвердить",s.id,"data-model-id='"+esc(s.logical_model_id||"")+"'")+btn("reject_benchmark_mapping","Отклонить",s.id,"class='btn danger'")+"</div>").join("");
      body=header("Модели","Все обнаруженные модели; без подтверждённых данных — «Не оценена». Правый клик открывает оценки и источники.",btn("refresh_ratings","Обновить рейтинги"))+
      "<div class='grid three'><article class='card'><h2>LiteLLM Proxy</h2>"+badge(data.server?.state)+"<p>"+esc(data.server?.address||"—")+"</p><div class='actions'>"+btn("server_start","Запуск")+btn("server_stop","Стоп")+btn("server_restart","Перезапуск")+"</div></article><article class='card'><h2>Подключения</h2><strong>"+data.credentials.length+"</strong><p class='hint'>Секреты в Windows Credential Manager</p></article><article class='card'><h2>Обнаруженные модели</h2><strong>"+models.length+"</strong><p class='hint'>Оценённые: "+models.filter(m=>m.rating?.score!=null).length+" · не оценены: "+models.filter(m=>m.rating?.score==null).length+"</p></article></div>"+
      "<article class='card catalog-card'><div class='card-header'><div><h2>Каталог моделей</h2><p class='hint'>Сначала оценённые модели по убыванию рейтинга, затем неоценённые. Оценки не подставляются для неизвестных моделей.</p></div><span class='badge'>"+sorted.length+" обнаружено</span></div><div class='model-list'>"+(catalogRows||"<p class='empty'>Нет обнаруженных моделей. Добавьте провайдера через локального помощника.</p>")+"</div></article>"+
      "<article class='card'><div class='card-header'><h2>Предложения сопоставления рейтингов</h2></div><p class='hint'>Это названия моделей из публичных бенчмарков (например Amazon Nova или Arch-Agent), а не подключённые модели и не доступные API-маршруты. Пока сопоставление не подтверждено, они не меняют каталог и рейтинг ваших подключений.</p><div class='credential-list'>"+(suggestions||"<p class='hint'>Неподтверждённых сопоставлений нет.</p>")+"</div></article>"+
      "<article class='card'><div class='card-header'><h2>Публичные рейтинги</h2>"+btn("refresh_ratings","Обновить сейчас")+"</div><p class='hint' id='rating-progress-inline'>"+esc(ratingProgress||"")+"</p><div class='credential-list'>"+(statusRows||"<p class='hint'>Источники ещё не обновлялись.</p>")+"</div><p class='hint'>Тестовые запросы к AI-моделям не выполняются. Источники с ограничениями доступа отмечены отдельно; при сбое кэш сохраняется.</p></article>";
    } else if(current==="agent"){
      const localModel=data.local_model||{}, modelLoaded=Boolean(localModel.loaded), modelInstalled=Boolean(localModel.installed);
      const messages=chatMessages.map(m=>"<div class='chat-message "+(m.role==="user"?"user":"assistant")+"'><div class='chat-role'>"+(m.role==="user"?"Вы":"Router Agent")+"</div><div class='chat-text'>"+esc(m.text)+"</div></div>").join("");
      const progress=localModel.progress||{}, total=Number(progress.total||0), received=Number(progress.received||0), progressPct=total>0?Math.min(100,Math.round(received/total*100)):null;
      const modelStatus=localModelBusy?"Подготовка…":(modelLoaded?"Запущена":(modelInstalled?"Остановлена":"Не установлена"));
      const modelMeta=[localModel.backend,localModel.context?"Контекст "+Number(localModel.context).toLocaleString("ru-RU"):"",localModel.context_fallback?"резерв "+Number(localModel.context_fallback).toLocaleString("ru-RU"):""].filter(Boolean).join(" · ")||"Параметры появятся после подключения локального backend.";
      body=header("Добавить модели","Локальный технический помощник управляет подключениями Router и проверяет изменения.")+
      "<article class='card local-model-card'><div class='card-header'><div><h2>Локальный ИИ-помощник</h2><p class='hint'>"+esc(localModel.name||"Модель ожидает настройки")+"</p></div><span class='badge "+(modelLoaded?"good":(localModelBusy?"warn":""))+"' id='local-model-status'>"+esc(localModel.status||modelStatus)+"</span></div><p class='hint'>После запуска запросы обрабатываются локально. Действия выполняются через ограниченные инструменты Router.</p><div class='local-model-meta' id='local-model-meta'>"+esc(modelMeta)+"</div>"+
      "<div class='local-model-progress' id='local-model-progress' "+(progressPct===null?"hidden":"")+"><div class='progress-track'><span id='local-model-progress-bar' style='width:"+(progressPct??0)+"%'></span></div><span id='local-model-progress-label'>"+(progressPct===null?"":received.toLocaleString("ru-RU")+" / "+total.toLocaleString("ru-RU")+" байт")+"</span></div>"+
      "<div class='actions'><button class='btn primary' type='button' data-action='local_model_prepare' "+(localModelBusy||modelLoaded?"disabled":"")+">"+(localModelBusy?"Подготовка…":(modelInstalled?"Запустить модель":"Подготовить локальную модель"))+"</button></div><p class='agent-progress' id='agent-progress' role='status' aria-live='polite'>"+esc(agentProgress||ratingProgress||"")+"</p></article>"+
      "<section class='agent-chat' aria-live='polite'>"+(messages||"<div class='agent-empty'><span class='icon'>smart_toy</span><h2>Что нужно настроить?</h2><p>Например: «Добавь провайдера и обнаружь доступные модели».</p></div>")+"</section>"+
      "<div class='agent-composer'><button class='agent-native-input' type='button' data-action='local_agent_run' "+(assistantBusy?"disabled":"")+">Напишите задачу локальному помощнику…</button><div class='agent-composer-footer'><span class='hint local-chat-hint'>Текст вводится в нативном окне Qt и не передаётся WebEngine</span><div class='agent-composer-right'>"+(assistantBusy?"<button class='btn danger' type='button' data-action='local_agent_cancel'>Стоп</button>":"")+"<button class='send-button' type='button' data-action='local_agent_run' title='Отправить' "+(assistantBusy?"disabled":"")+">↑</button></div></div></div>";
    } else if(current==="providers"){
      const candidateModels=data.assistant_models||[];
      body=header("Провайдеры","LiteLLM adapter и пользовательские API.")+
      "<article class='card'><h2>Добавить провайдера</h2><form data-form='create_provider' class='form-grid'><label class='field'>Название<input name='name' required></label><label class='field'>Adapter<input name='adapter' placeholder='openai-compatible' required></label><label class='field wide'>Base URL<input name='base_url' type='url' required></label><label class='field'>API Protocol<select name='protocol'><option value='openai'>OpenAI Compatible</option><option value='anthropic'>Anthropic Compatible</option><option value='gemini'>Gemini</option></select></label><button class='btn primary' type='submit'>Сохранить</button></form></article>"+
      "<article class='card'><h2>Подключённые провайдеры</h2><div class='table-wrap'><table><thead><tr><th>Название</th><th>Adapter</th><th>Protocol</th><th>Base URL</th><th>Модели-кандидаты</th><th>Регистрация / документация</th><th>Действия</th></tr></thead><tbody>"+(data.providers.map(p=>"<tr><td>"+esc(p.name)+"</td><td>"+esc(p.adapter)+"</td><td>"+esc(p.protocol)+"</td><td>"+esc(p.base_url)+"</td><td>"+esc(candidateModels.filter(m=>m.provider_id===p.id).map(m=>m.model_id+((m.categories||[]).length?" ("+m.categories.join(", ")+")":"")).join("\n")||"—")+"</td><td>"+esc((p.registration_links||[]).join("\n")||"—")+"</td><td>"+btn("edit_provider","Изменить",p.id)+btn("delete_provider","Удалить",p.id,"class='btn danger'")+"</td></tr>").join("")||"<tr><td class='empty' colspan='7'>Нет провайдеров.</td></tr>")+"</tbody></table></div><p class='hint'>Модели из постов сохраняются как кандидаты, а не как активные маршруты. Публичные API-ключи из постов не сохраняются; ссылки и категории попадают в каталог.</p></article>";
    } else if(current==="keys"){
      const azureProviders=data.providers.filter(p=>String(p.adapter||"").toLowerCase()==="azure");
      const keyRows=data.credentials.map(c=>"<tr><td>"+esc(c.name)+"</td><td>"+esc((data.providers.find(p=>p.id===c.provider_id)||{}).name||c.provider_id)+"</td><td>"+esc(c.priority)+"</td><td>"+badge(c.status)+"</td><td>"+btn("check_credential","Проверить",c.id)+btn("discover_key","Модели",c.id)+btn("rename_key","Имя",c.id)+btn("priority_key","Приоритет",c.id)+btn("replace_key","Заменить ключ",c.id)+btn("toggle_key",c.status==="active"?"Отключить":"Включить",c.id,"data-status='"+(c.status==="active"?"disabled":"active")+"'")+btn("delete_credential","Удалить",c.id,"class='btn danger'")+"</td></tr>").join("");
      body=header("API-ключи","Секреты доступны только Python и Windows Credential Manager.")+ 
      "<article class='card'><h2>Добавить credential</h2>"+(data.providers.length?"<form data-form='create_credential' class='form-grid'><label class='field'>Провайдер<select name='provider_id'>"+options(data.providers.map(p=>[p.id,p.name]))+"</select></label><label class='field'>Название ключа<input name='name' placeholder='Основной'></label><label class='field'>Приоритет<input name='priority' type='number' value='0'></label><label class='field'>Модель по умолчанию<input name='model'></label><p class='hint wide'>Ключ вводится в системном диалоге и сохраняется только в Credential Manager. Добавляйте лишь ключ, выданный вам с разрешением владельца: использование API может быть платным. Сомневаетесь — обсудите с родителем/опекуном. ИИ из постов секреты не копирует.</p><button class='btn primary' type='submit'>Добавить мой ключ</button></form>":"<p>Сначала создайте провайдера.</p>"+btn("go-providers","Провайдеры"))+"</article>"+
      (azureProviders.length?"<article class='card'><h2>Подключить Azure через Entra OAuth</h2><p class='hint'>Используйте App Registration с доступом к Azure OpenAI. Client Secret вводится только в системном окне и сохраняется в Credential Manager.</p><form data-form='create_azure_credential' class='form-grid'><input type='hidden' name='auth_type' value='azure_entra_client_credentials'><label class='field'>Azure-подключение<select name='provider_id'>"+options(azureProviders.map(p=>[p.id,p.name]))+"</select></label><label class='field'>Название<input name='name' placeholder='Рабочее Entra'></label><label class='field'>Tenant ID<input name='tenant_id' required></label><label class='field'>Client ID<input name='client_id' required></label><label class='field'>Модель / deployment<input name='model' placeholder='deployment-name'></label><button class='btn primary' type='submit'>Подключить OAuth</button></form></article>":"")+
      "<article class='card'><h2>Ключи</h2><div class='table-wrap'><table><thead><tr><th>Имя</th><th>Провайдер</th><th>Приоритет</th><th>Состояние</th><th>Действия</th></tr></thead><tbody>"+(keyRows||"<tr><td colspan='5' class='empty'>Ключей нет.</td></tr>")+"</tbody></table></div></article>";
    } else if(current==="matching"){
      body=header("Сопоставление","Новые модели остаются раздельными. Объединяйте только те источники, которые сами проверили.")+ 
      "<article class='card'><h2>Предложения объединения</h2><div class='table-wrap'><table><thead><tr><th>Модель 1</th><th>Модель 2</th><th>Почему</th><th></th></tr></thead><tbody>"+((data.suggestions||[]).map(s=>"<tr><td>"+esc(modelLabel(data.models.find(m=>m.id===s.first_model_id)||{name:s.first_model_id}))+"</td><td>"+esc(modelLabel(data.models.find(m=>m.id===s.second_model_id)||{name:s.second_model_id}))+"</td><td>"+esc(s.reason)+"</td><td>"+btn("resolve_match","Объединить",s.id,"data-decision='accept'")+btn("resolve_match","Отклонить",s.id,"data-decision='reject'")+"</td></tr>").join("")||"<tr><td class='empty' colspan='4'>Предложений нет.</td></tr>")+"</tbody></table></div></article>"+
      "<article class='card'><h2>Источники моделей</h2><div class='table-wrap'><table><thead><tr><th>Модель</th><th>Ключ</th><th>Model ID</th><th>Приоритет</th><th>Статус</th><th></th></tr></thead><tbody>"+sources.map(x=>"<tr><td>"+esc(x.m.name)+"</td><td>"+esc(x.s.credential_name)+"</td><td><code>"+esc(x.s.model_id)+"</code></td><td>"+esc(x.s.priority)+" "+btn("priority_source","↑",x.s.id,"data-delta='-1'")+btn("priority_source","↓",x.s.id,"data-delta='1'")+"</td><td>"+badge(x.s.status)+"</td><td>"+btn("edit_source_id","Model ID",x.s.id)+btn("toggle_source",x.s.enabled?"Отключить":"Включить",x.s.id,"data-enabled='"+(!x.s.enabled)+"'")+btn("split_source","Разделить",x.s.id)+"</td></tr>").join("")+"</tbody></table></div></article>"+
      "<article class='card'><h2>Название и алиасы</h2><div class='credential-list'>"+data.models.map(m=>"<div class='credential'><strong>"+esc(m.name)+"</strong><span class='hint'>"+esc((m.aliases||[]).join(', ')||'Алиасов нет')+"</span>"+btn("rename_model","Имя",m.id)+btn("add_alias","Добавить алиас",m.id)+"</div>").join("")+"</div></article>"+
      "<article class='card'><h2>Объединить вручную</h2><form data-form='merge_models' class='inline'><select name='target_id'>"+options(data.models.map(m=>[m.id,modelLabel(m)]))+"</select><select name='source_id'>"+options(data.models.map(m=>[m.id,modelLabel(m)]))+"</select><button class='btn primary'>Объединить</button></form></article>"+
      "<article class='card'><h2>Добавить модель вручную</h2><form data-form='add_manual_model' class='inline'><select name='credential_id'>"+options(data.credentials.map(c=>[c.id,c.name]))+"</select><input name='model_id' placeholder='Реальный Model ID' required><button class='btn'>Добавить</button></form></article>";
    } else if(current==="types"){
      body=header("Типы моделей","Пользовательские типы можно добавлять, переименовывать и удалять.")+
      "<article class='card'><h2>Категории</h2><div class='credential-list'>"+data.categories.map(c=>"<div class='credential'><strong>"+esc(c.name)+"</strong><span>"+(c.is_custom?"Пользовательский":"Стандартный")+"</span>"+btn("rename_category","Переименовать",c.id)+(c.is_custom?btn("delete_category","Удалить",c.id,"class='btn danger'"):"")+"</div>").join("")+"<div class='add-type'>"+btn("add_category","+ Добавить свой тип")+"</div></div></article>"+
      "<article class='card'><h2>Назначение типов</h2><p class='hint'>Основным становится первый выбранный тип. Выбор нескольких типов поддерживается.</p>"+data.models.map(m=>"<div class='credential'><strong>"+esc(m.name)+"</strong><select multiple data-categories='"+esc(m.id)+"'>"+data.categories.map(c=>"<option value='"+esc(c.id)+"' "+((m.categories||[]).some(x=>x.id===c.id)?"selected":"")+">"+esc(c.name)+"</option>").join("")+"</select>"+btn("save_model_categories","Сохранить",m.id)+"</div>").join("")+"</article>";
    } else if(current==="assistant"){
      const draft=assistantDraft;
      const importedCards=(draft?.import_report||[]).map(p=>"<div class='credential'><strong>"+esc(p.provider)+"</strong><span>Модели-кандидаты: "+esc((p.models||[]).join(", ")||"не найдены")+"</span><span>Найдено ключей: "+esc(p.key_count||0)+" · маски: "+esc((p.key_masks||[]).join(", ")||"нет")+"</span><span>Секреты из поста не сохранены и не подключены</span></div>").join("");
      const skippedCards=(draft?.import_summary?.skipped||[]).map(p=>"<p class='hint'>Не добавлено: "+esc(p.name)+" — "+esc(p.reason)+"</p>").join("");
      const reportLinks=(draft?.saved_links||[]).map(x=>"<div>"+esc(x)+"</div>").join("")||"Ссылок нет";
      body=header("Локальный ИИ-помощник","Пост разбирается локально. Публичные ключи не копируются в хранилище — только маски в отчёт.")+ 
      "<article class='card'><div class='card-header'><h2>Локальная модель</h2>"+badge(assistantBusy?"Загружается / работает":"Не запущена")+"</div><p class='hint'>Qwen 1.5B · около 1,12 ГБ при первом запуске. Посты не отправляются в облако. ИИ может ошибаться — перед импортом проверьте найденные данные.</p>"+btn("assistant_prepare",assistantBusy?"Подождите…":"Скачать и запустить локально")+"</article>"+
      "<article class='card'><h2>Этап 1 · Разбор поста</h2><form data-form='assistant_analyze'><label class='field'>Вставьте текст публикации<textarea name='post_text' rows='10' maxlength='24000' placeholder='Текст поста, где опубликованы API-провайдер, ключи и модели' required></textarea></label><div class='actions'><button class='btn primary' type='submit' "+(assistantBusy?"disabled":"")+">"+(assistantBusy?"Идёт локальный анализ…":"Разобрать и сохранить сведения о провайдере")+"</button></div></form><p class='hint'>Провайдеры, модели-кандидаты и ссылки сохраняются автоматически. Найденные API-ключи только маскируются и НЕ сохраняются: публичный пост не доказывает разрешение владельца. Не вводите чужой ключ в Router. Для своего или явно выданного вам ключа используйте обычную форму API-ключей после проверки условий тарифа; при сомнении попросите родителя/опекуна помочь.</p></article>"+
      (draft?"<article class='card'><h2>Сохранено · краткий отчёт</h2><p class='hint'>Провайдеров: "+esc(draft.import_summary?.providers_saved||0)+" · моделей-кандидатов: "+esc(draft.import_summary?.models_saved||0)+" · ссылок: "+esc(draft.import_summary?.links_saved||0)+" · API-ключей найдено/сохранено: "+esc(draft.import_summary?.keys_found||0)+" / "+esc(draft.import_summary?.keys_saved||0)+".</p>"+(draft.warnings||[]).map(x=>"<p class='hint'>⚠ "+esc(x)+"</p>").join("")+skippedCards+"<div class='credential-list'>"+(importedCards||"<p class='hint'>Провайдеры не распознаны.</p>")+"</div><h3>Ссылки</h3><div class='log-output'>"+reportLinks+"</div><div class='actions'>"+btn("assistant_close_report","Закрыть отчёт")+"</div><p class='hint'>Новые provider/model сведения сохранены; маршрутов с ключами не создано и запросы не отправлялись.</p></article>":"");
      body+=(data.assistant_links||[]).length?"<article class='card'><h2>Сохранённые ссылки</h2><div class='log-output'>"+(data.assistant_links||[]).map(x=>"<div>"+esc(x)+"</div>").join("")+"</div></article>":"";
      body+="<article class='card'><h2>Telegram</h2><p class='hint'>В этой версии Router не входит в Telegram-аккаунт и не читает историю каналов. Для приватности вставляйте текст публикации вручную в Этапе 1. Любой будущий доступ к аккаунту нужно отдельно проверить с владельцем аккаунта и взрослым; API Hash, коды входа и пароль 2FA никогда не отправляйте в чат.</p></article>";
    } else if(current==="excluded"){
      body=header("Отключённые источники","Состояние независимо для каждого API Key + Model ID.")+
      "<article class='card'><div class='table-wrap'><table><thead><tr><th>Модель</th><th>Провайдер</th><th>Ключ</th><th>Model ID</th><th>Причина</th><th></th></tr></thead><tbody>"+((data.excluded||[]).map(s=>"<tr><td>"+esc(s.name||s.model_id)+"</td><td>"+esc(s.provider_name)+"</td><td>"+esc(s.credential_name)+"</td><td><code>"+esc(s.model_id)+"</code></td><td>"+esc(s.excluded_reason||s.status)+"</td><td>"+btn("restore_source","Восстановить",s.id,"class='btn primary'")+"</td></tr>").join("")||"<tr><td colspan='6' class='empty'>Отключённых источников нет.</td></tr>")+"</tbody></table></div></article>";
    } else if(current==="logs"){
      body=header("Журнал","Ошибки и состояние сервера.",btn("save_logs","Сохранить"))+
      "<article class='card'><h2>Последние запросы</h2><div class='table-wrap'><table><thead><tr><th>Время</th><th>Источник</th><th>Событие</th><th>HTTP</th></tr></thead><tbody>"+((data.history||[]).slice(-100).reverse().map(h=>{const s=data.models.flatMap(m=>m.sources||[]).find(x=>x.id===h.source_id);return "<tr><td>"+esc(new Date((h.time||0)*1000).toLocaleString())+"</td><td>"+esc(s?(s.credential_name+" / "+s.model_id):h.source_id)+"</td><td>"+esc(h.event)+"</td><td>"+esc(h.status||h.error_type||"—")+"</td></tr>";}).join("")||"<tr><td class='empty' colspan='4'>Событий ещё нет.</td></tr>")+"</tbody></table></div></article><article class='card'><h2>Ошибки</h2><div class='log-output'>"+(data.errors||[]).map(x=>"<div class='log-line error'>"+esc(x)+"</div>").join("")+"</div></article><article class='card'><h2>Состояние Proxy</h2><div class='log-output'>"+(data.logs||[]).slice(-500).map(x=>"<div class='log-line "+(/ERROR/i.test(x)?"error":"info")+"'>"+esc(x)+"</div>").join("")+"</div><div class='actions'>"+btn("clear_logs","Очистить журнал","","class='btn danger'")+"</div></article>";
    } else {
      const s=data.settings||{};
      body=header("Настройки","Host, port, запуск и master key.")+
      "<article class='card'><form data-form='save_settings' class='form-grid'><label class='field'>Host<input name='host' value='"+esc(s.host||"127.0.0.1")+"' required></label><label class='field'>Port<input type='number' name='port' value='"+esc(s.port||4000)+"' min='1' max='65535'></label><label class='field'>Стратегия<select name='routing_strategy'><option value='priority' "+((s.routing_strategy||"priority")==="priority"?"selected":"")+">Последовательно по приоритетам</option><option value='simple-shuffle' "+(s.routing_strategy==="simple-shuffle"?"selected":"")+">Автоматическая балансировка</option><option value='least-busy' "+(s.routing_strategy==="least-busy"?"selected":"")+">Наименее загруженный</option><option value='latency-based-routing' "+(s.routing_strategy==="latency-based-routing"?"selected":"")+">Минимальная задержка</option></select></label><label class='field'>Приоритетный API-ключ<select name='manual_route_env'><option value=''>Автоматически / по приоритету</option>"+options(data.credentials.map(c=>[c.keyring_ref,c.name]),s.manual_route_env||"")+"</select></label><label class='field'>Параллельные запросы<input name='max_concurrent_requests' type='number' min='1' value='"+esc(s.max_concurrent_requests||5)+"'></label><label class='field'>Timeout, секунд<input name='request_timeout_seconds' type='number' min='5' value='"+esc(s.request_timeout_seconds||600)+"'></label><label class='field'>Обновление каталога, часов<input name='discovery_interval_hours' type='number' min='1' value='"+esc(s.discovery_interval_hours||24)+"'></label><label class='check'><input name='auto_start_server' type='checkbox' "+(s.auto_start_server?"checked":"")+"> Автозапуск Proxy</label><button class='btn primary'>Сохранить</button>"+btn("copy_api_address","Копировать API URL")+btn("copy_master_key","Копировать master key")+"</form></article><article class='card'><h2>Защита доступа</h2><p class='hint'>Master key хранится в Credential Manager; UI не получает значение.</p>"+btn("regenerate_master_key","Создать новый master key","", "class='btn danger'")+btn("list_backups","Список резервных копий")+"</article>";
    }
    $("#navigation").innerHTML=nav;
    $("#content").innerHTML="<section class='page'>"+body+"</section>";
    const status=data.server?.state||"Нет данных";$("#side-status").textContent=status;$("#side-address").textContent=data.server?.address||"—";
    $("#storage-label").textContent="Хранилище секретов: Windows Credential Manager";
  }
  async function refresh(){if(!api)return;try{data={...data,...await req("snapshot")};draw();}catch(e){notify(e.message,true);}}
  function draw(force=false){
      const localModelForRender=data.local_model?{...data.local_model,progress:undefined}:null;
    const state={server:{state:data.server?.state,address:data.server?.address,pid:data.server?.pid},settings:data.settings,
      routes:data.routes,providers:data.providers,credentials:data.credentials,models:data.models,categories:data.categories,
      excluded:data.excluded,suggestions:data.suggestions,assistant_links:data.assistant_links,assistant_models:data.assistant_models,
       chatMessages,assistantBusy,localModelBusy,chatImages,local_model:localModelForRender};
    if(current==="logs")Object.assign(state,{logs:data.logs,errors:data.errors,history:data.history});
    const fingerprint=JSON.stringify({page:current,state});
    if(!force&&fingerprint===renderedFingerprint)return;
    const active=document.activeElement;
    if(!force&&active&&active.matches&&active.matches("input,textarea,select")){pendingRender=true;return;}
    pendingRender=false;renderedFingerprint=fingerprint;const oldPage=renderedPage,scrollTop=$("#content").scrollTop;views();if(oldPage===current)$("#content").scrollTop=scrollTop;renderedPage=current;
  }
  function updateInlineProgress(incoming){
    const progressKeys=["agent_progress","benchmark_progress","local_model"];
    if(!Object.keys(incoming).length)return false;
    if(incoming.agent_progress){const p=incoming.agent_progress;agentProgress=p.state==="downloading"?(String(p.message||("Загрузка локальной модели: "+Number(p.received||0).toLocaleString("ru-RU")+" / "+Number(p.total||0).toLocaleString("ru-RU")+" байт"))):(({running:"Запущена локальная модель…",tool:"Выполняю действие Router…",completed:"Проверяю результат…"})[p.state]||String(p.state||""));}
    if(incoming.benchmark_progress){const progress=incoming.benchmark_progress;ratingProgress=typeof progress==="string"?progress:String(progress?.text||"Обновление рейтингов…");}
    if(incoming.local_model){data={...data,local_model:{...(data.local_model||{}),...incoming.local_model}};if(Object.keys(incoming.local_model).every(k=>k==="progress"))delete incoming.local_model;}
    const status=$("#local-model-status"),progressEl=$("#local-model-progress"),label=$("#local-model-progress-label"),bar=$("#local-model-progress-bar"),progressText=$("#agent-progress");
    if(status&&incoming.local_model){const model=data.local_model||{};status.textContent=model.status||(model.loaded?"Запущена":(localModelBusy?"Подготовка…":"Остановлена"));status.className="badge "+(model.loaded?"good":(localModelBusy?"warn":""));}
    if(progressEl&&incoming.local_model){const p=data.local_model?.progress||{},total=Number(p.total||0),received=Number(p.received||0);progressEl.hidden=total<=0;if(total>0){const pct=Math.min(100,Math.round(received/total*100));if(bar)bar.style.width=pct+"%";if(label)label.textContent=received.toLocaleString("ru-RU")+" / "+total.toLocaleString("ru-RU")+" байт";}}
    if(progressText)progressText.textContent=agentProgress||"";
    const ratingText=$("#rating-progress-inline");if(ratingText)ratingText.textContent=ratingProgress||"";
    delete incoming.agent_progress;delete incoming.benchmark_progress;
    return Object.keys(incoming).length===0;
  }
  document.addEventListener("focusout",e=>{
    if(!pendingRender)return;
    const fromForm=e.target.closest("form"),to=e.relatedTarget;
    if(fromForm&&to&&to.closest&&to.closest("form")===fromForm)return;
    requestAnimationFrame(()=>draw());
  });
  function values(form){const obj={};new FormData(form).forEach((v,k)=>obj[k]=v);form.querySelectorAll("input[type=checkbox]").forEach(x=>obj[x.name]=x.checked);return obj;}
  async function openRating(m){
    const r=m.rating||{}, fields=[["coding","Программирование"],["reasoning","Интеллект и рассуждения"],["complex_tasks","Сложные задачи"],["stability","Стабильность"],["speed","Скорость"]],latest=(m.rating_history||[])[0];
    const ids=(m.sources||[]).map(s=>"<div class='credential'><strong>"+esc(s.provider_name)+" · "+esc(s.credential_name)+"</strong><code>"+esc(s.model_id)+"</code><span>"+esc(s.status||"—")+"</span>"+btn("edit_source_id","Изменить оригинальный ID",s.id)+"</div>").join("")||"Источник не добавлен";
    const history=(m.rating_history||[]).slice(0,8).map(h=>"<div>"+esc(h.computed_at)+" · "+esc(h.score??"—")+" · "+esc(h.status)+" · версия "+esc(h.algorithm_version)+"</div>").join("")||"Истории оценок пока нет";
    const coverage=latest?"<p class='hint'>Внешнее покрытие: "+Math.round(Number(latest.external_coverage||0)*100)+"% · локальное: "+Math.round(Number(latest.local_coverage||0)*100)+"%</p>":"<p class='hint'>Статус: "+esc(r.score==null?"Не оценена":"Частичная")+". Пропущенные оценки не заменяются нулём.</p>";
    const formula="<p class='hint rating-formula'>Итог = 70% внешнего рейтинга + 30% локальных оценок, если обе части есть; иначе используется имеющаяся часть без штрафа. Покрытие показывает долю поддерживаемых пар «источник × специализация» с подтверждённым сопоставлением и сравнимыми данными. Отсутствующие значения не равны нулю; оценки характеристик могут не усредняться обратно в общий итог.</p>";
    $("#modal-body").innerHTML="<div class='modal-content'><div class='card-header'><h2>"+esc(m.name)+" — модель, источники и оценки</h2><button class='btn' data-action='close-modal'>×</button></div><div class='actions'>"+btn("rename_model","Изменить отображаемое имя",m.id)+btn("add_alias","Добавить alias",m.id)+btn("set_model_predecessor","Указать прямого предшественника",m.id)+"</div>"+coverage+formula+"<h3>Оригинальные ID источников</h3><div class='credential-list'>"+ids+"</div><h3>История пересчётов</h3><div class='log-output rating-evidence'>"+history+"</div><details><summary>Ручная корректировка (0–100)</summary><p class='hint'>Укажите подтверждённые значения; пустое поле означает N/A.</p><form data-form='rating' data-id='"+esc(m.id)+"'><div class='rating-grid'>"+fields.map(f=>"<label class='field'>"+f[1]+"<input type='number' min='0' max='100' step='.1' name='"+f[0]+"' value='"+esc(r[f[0]]??"")+"'></label>").join("")+"</div><label class='field'>Источники<input name='sources' value='"+esc((r.sources||[]).join(", "))+"'></label><label class='field'>Дата<input type='date' name='date' value='"+esc(r.date||"") +"'></label><label class='field'>Обоснование/достоверность<input name='confidence' value='"+esc(r.confidence||"") +"'></label><button class='btn primary'>Сохранить оценки</button></form></details></div>";$("#modal").showModal();
  }
  document.addEventListener("click",async e=>{
    const tab=e.target.closest("[data-page]");if(tab){current=tab.dataset.page;draw(true);return;}
    const windowControl=e.target.closest("[data-window]");if(windowControl){try{await act("window_action",{action:windowControl.dataset.window});}catch(_){}return;}
    const b=e.target.closest("[data-action]");if(!b)return;const a=b.dataset.action,id=b.dataset.id;
    try{
      if(a.startsWith("go-")){current=a.slice(3);draw(true);}
      else if(["server_start","server_stop","server_restart","discover","copy_api_address","copy_master_key","regenerate_master_key","clear_logs","save_logs","list_backups","refresh_ratings"].includes(a))await act(a);
      else if(a==="local_model_prepare"){
        localModelBusy=true;agentProgress="Подготавливаю локальную модель…";draw(true);
        try{const result=await req("local_model_prepare");if(result?.local_model)data={...data,local_model:{...(data.local_model||{}),...result.local_model}};await refresh();agentProgress="Локальная модель готова.";}
        catch(error){agentProgress="Не удалось запустить локальную модель: "+(error.message||"ошибка");notify(error.message||"Не удалось запустить локальную модель.",true);}
        finally{localModelBusy=false;draw(true);}
      }
      else if(a==="local_agent_run"){
        assistantBusy=true;agentProgress="Проверяю локальную модель и открываю защищённый ввод…";draw(true);
        try{
          const result=await req("local_agent_run",{});
          chatMessages.push({role:"user",text:"Локальная задача отправлена"});
          chatMessages.push({role:"assistant",text:result.text||"Задача завершена."});
          agentProgress="Проверка результата завершена.";await refresh();
        }catch(error){
          agentProgress="Задача не завершена.";
          if(!String(error.message||"").includes("отменена"))chatMessages.push({role:"assistant",text:"! "+(error.message||"задача не выполнена")});
          notify(error.message||"Задача не выполнена.",true);
        }finally{assistantBusy=false;localModelBusy=false;draw(true);}
      }
      else if(a==="local_agent_cancel"){agentProgress="Отменяю текущую задачу…";draw();try{await req("local_agent_cancel");}catch(error){notify(error.message||"Не удалось отменить задачу.",true);}}
      else if(a==="toggle_model_tools"){
        const enabled=b.dataset.enabled==="true";if(enabled&&!confirm("Подтвердите, что этот провайдер разрешает function calling для модели "+(b.dataset.name||"")+". Проверочные запросы не отправляются; модель может всё равно не поддерживать инструменты."))return;
        await act("set_model_tool_support",{model_id:id,enabled});
      }
      else if(a==="set_model_predecessor"){
        const candidates=data.models.filter(m=>m.id!==id),list=candidates.map(m=>m.id+" — "+m.name).join("\n");
        const predecessor=prompt("Введите ID прямого предшественника (только та же линейка и класс):\n"+list);if(!predecessor)return;
        const selected=candidates.find(m=>m.id===predecessor.trim()||m.name===predecessor.trim());if(!selected){notify("Модель-предшественник не найдена.",true);return;}
        if(!confirm("Подтвердите, что «"+selected.name+"» — прямой предшественник «"+(data.models.find(m=>m.id===id)?.name||"")+"» того же класса. Будет создана только помеченная предварительная оценка +1; это не измеренное улучшение."))return;
        await act(a,{model_id:id,predecessor_model_id:selected.id,same_class_confirmed:true});
      }
      else if(a==="confirm_benchmark_mapping"){
        let modelId=b.dataset.modelId;if(!modelId)modelId=prompt("ID логической модели для подтверждения:\n"+data.models.map(m=>m.id+" — "+m.name).join("\n"));
        if(modelId)await act(a,{id,model_id:modelId});
      }
      else if(a==="reject_benchmark_mapping")await act(a,{id});
      else if(a==="assistant_prepare"){assistantBusy=true;draw(true);try{await act(a);}finally{assistantBusy=false;draw(true);}}
      else if(a==="assistant_close_report"){assistantDraft=null;draw(true);}
      else if(a==="window_action")await act(a,{action:b.dataset.window});
      else if(a==="check_credential")await act(a,{id});
      else if(a==="discover_key")await act("discover",{credential_id:id});
      else if(a==="delete_credential"){if(confirm("Удалить key и его источники?"))await act(a,{id});}
      else if(a==="rename_key"){const c=data.credentials.find(x=>x.id===id),name=prompt("Имя ключа",c?.name||"");if(name)await act("update_credential",{id,name});}
      else if(a==="replace_key"){const c=data.credentials.find(x=>x.id===id);await act("replace_key",{id,auth_type:c?.auth_type});}
      else if(a==="edit_provider"){const p=data.providers.find(x=>x.id===id);if(!p)return;const name=prompt("Название",p.name);if(name===null)return;const adapter=prompt("Adapter",p.adapter);if(adapter===null)return;const base_url=prompt("Base URL",p.base_url);if(base_url===null)return;const protocol=prompt("Protocol: openai / anthropic / gemini",p.protocol);if(protocol!==null)await act("update_provider",{id,name,adapter,base_url,protocol});}
      else if(a==="delete_provider"){if(confirm("Удалить провайдера? Сначала удалите его API-ключи."))await act("delete_provider",{id});}
      else if(a==="priority_key"){const c=data.credentials.find(x=>x.id===id),priority=prompt("Приоритет (меньше = выше)",String(c?.priority||0));if(priority!==null&&priority!=="")await act("update_credential",{id,priority:Number(priority)});}
      else if(a==="toggle_key"){
        if(b.dataset.status==="active"&&!confirm("Включить этот API-ключ? Проверьте, что владелец разрешил его использование и что тариф/лимиты понятны: запросы могут быть платными. Если вы несовершеннолетний пользователь, попросите родителя или опекуна проверить условия. Router не запускает тестовые запросы автоматически."))return;
        await act("update_credential",{id,status:b.dataset.status});
      }
      else if(a==="toggle_source"){
        if(b.dataset.enabled==="true"&&!confirm("Включить источник модели? Используйте только ключ, на который у вас есть разрешение. Запросы к провайдеру могут стоить денег; проверьте лимиты и при необходимости попросите родителя/опекуна. Автоматических тестовых запросов не будет."))return;
        await act("update_source",{id,enabled:b.dataset.enabled==="true"});
      }
      else if(a==="priority_source"){const s=data.models.flatMap(m=>m.sources||[]).find(x=>x.id===id);await act("update_source",{id,priority:Number(s?.priority||0)+Number(b.dataset.delta||0)});}
      else if(a==="edit_source_id"){const s=data.models.flatMap(m=>m.sources||[]).find(x=>x.id===id),model_id=prompt("Реальный Model ID",s?.model_id||"");if(model_id)await act("update_source",{id,model_id});}
      else if(a==="rename_model"){const m=data.models.find(x=>x.id===id),name=prompt("Отображаемое название модели",m?.name||"");if(name)await act("rename_model",{id,name});}
      else if(a==="add_alias"){const alias=prompt("Новый публичный alias");if(alias)await act("add_alias",{id,alias});}
      else if(["split_source","restore_source"].includes(a))await act(a,{id});
      else if(a==="resolve_match")await act(a,{id,decision:b.dataset.decision});
      else if(a==="add_category"){const name=prompt("Название пользовательского типа");if(name)await act("create_category",{name});}
      else if(a==="rename_category"){const c=data.categories.find(x=>x.id===id),name=prompt("Название категории",c?.name||"");if(name)await act(a,{id,name});}
      else if(a==="delete_category"){if(confirm("Удалить тип? Модели сохранятся."))await act(a,{id});}
      else if(a==="save_model_categories"){const sel=document.querySelector("[data-categories='"+CSS.escape(id)+"']"),categories=[...sel.selectedOptions].map(x=>x.value);await act("update_model",{id,categories,primary_category_id:categories[0]||null});}
      else if(a==="close-modal")$("#modal").close();
    }catch(_){}
  });
  document.addEventListener("submit",async e=>{
    const f=e.target.closest("[data-form]");if(!f)return;e.preventDefault();let p=values(f),a=f.dataset.form;
    try{
      if(a==="save_settings"){p.port=Number(p.port);p.max_concurrent_requests=Number(p.max_concurrent_requests);p.request_timeout_seconds=Number(p.request_timeout_seconds);await act(a,p);}
      else if(a==="rating"){const rating={};for(const k of ["coding","reasoning","complex_tasks","stability","speed"])rating[k]=p[k]===""?null:Number(p[k]);const sources=p.sources.split(",").map(x=>x.trim()).filter(Boolean);await act("save_local_rating",{id:f.dataset.id,rating,sources,date:p.date||null,confidence:p.confidence||"",note:p.confidence||"Ручная оценка пользователя"});$("#modal").close();}
      else if(a==="assistant_analyze"){assistantBusy=true;draw(true);try{assistantDraft=await act(a,{text:p.post_text});}finally{assistantBusy=false;draw(true);}}
      else await act(a,p);
    }catch(_){}
  });
  document.addEventListener("contextmenu",e=>{const r=e.target.closest("[data-model]");if(!r)return;e.preventDefault();const m=data.models.find(x=>x.id===r.dataset.model);if(m)openRating(m);});
  function connect(){
    if(!window.QWebChannel||!window.qt?.webChannelTransport){notify("QWebChannel не подключён.",true);return;}
    new QWebChannel(qt.webChannelTransport,ch=>{
      api=ch.objects.backend;
      api.response.connect((id,resultJson)=>{const p=pending[id];if(!p)return;delete pending[id];let result;try{result=JSON.parse(resultJson);}catch(_){p.reject(Error("Повреждённый ответ Python."));return;}result.ok?p.resolve(result.data):p.reject(Error(result.error||"Ошибка"));});
      api.changed.connect(snapshotJson=>{try{const incoming=JSON.parse(snapshotJson);if(updateInlineProgress(incoming))return;if(incoming.agent_progress){const p=incoming.agent_progress;agentProgress=({running:"Запущена локальная модель…",tool:"Выполняю действие Router…",completed:"Проверяю результат…"})[p.state]||String(p.state||"");delete incoming.agent_progress;}if(incoming.benchmark_progress){ratingProgress=incoming.benchmark_progress;delete incoming.benchmark_progress;}data={...data,...incoming};draw();}catch(_){notify("Не удалось разобрать состояние Router.",true);}});
      api.notice.connect(handleNotice);
      refresh();
    });
  }
  if(document.readyState==="loading")document.addEventListener("DOMContentLoaded",connect,{once:true});else connect();
})();
