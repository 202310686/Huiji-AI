"""Light meeting workspace. Presentation only; engines and storage stay shared."""
from html import escape
from meeting_history import History
from desktop_core import pending_tasks
from meeting_labels import short_title

CSS='''
/* 会记：墨绿、纸面与时间标记。Design workflow: unslop by @heydamir, CC BY 4.0. */
:root{color-scheme:light}
body{margin:0;background:#f5f6f7!important}
.gradio-container,.dark .gradio-container{
 --body-background-fill:#f5f6f7;--background-fill-primary:#fff;--background-fill-secondary:#f6f7f8;
 --block-background-fill:#fff;--block-border-color:#e1e5e8;--block-label-background-fill:transparent;
 --block-label-text-color:#53616b;--block-label-text-size:13px;--block-label-text-weight:500;--block-label-padding:0px;
 --block-title-text-color:#202e35;--body-text-color:#25333b;--body-text-color-subdued:#61707a;
 --input-background-fill:#fff;--input-border-color:#d7dde1;--input-text-color:#25333b;
 --input-placeholder-color:#7b8790;--input-radius:8px;--block-radius:8px;
 --button-primary-background-fill:#29665a;--button-primary-background-fill-hover:#20554b;
 --button-primary-border-color:#29665a;--button-primary-text-color:#fff;
 --button-secondary-background-fill:#fff;--button-secondary-background-fill-hover:#f3f5f6;
 --button-secondary-border-color:#d7dde1;--button-secondary-text-color:#42515b;
 width:100%!important;max-width:1480px!important;min-width:0!important;margin:0 auto!important;
 padding:0 32px 32px!important;box-sizing:border-box!important;
 font-family:"Segoe UI","Microsoft YaHei UI","Microsoft YaHei",sans-serif!important;
 font-size:14px!important;color:#25333b!important;
}
*,*:before,*:after{box-sizing:border-box}
footer{display:none!important}
.app-brand{display:flex;justify-content:space-between;align-items:center;gap:16px;padding:20px 0 12px}
.brand-lockup{display:flex;align-items:center;gap:12px;min-width:0}
.brand-icon{display:grid;place-items:center;flex:0 0 36px;width:36px;height:36px;border-radius:10px;background:#29665a;color:#fff;font-size:22px;font-weight:500}
.brand-name{display:flex;align-items:baseline;gap:16px;font-size:23px;font-weight:600;color:#233a34;letter-spacing:0}
.brand-name small{font-size:12px;font-weight:400;color:#67747d;letter-spacing:0}
.local-badge{display:flex;align-items:center;gap:8px;white-space:nowrap;font-size:12px;color:#536760}
.local-badge i{width:6px;height:6px;background:#397c65;border-radius:50%}
#startup-model-status{min-height:0!important;padding:0!important;margin:0 0 12px!important;background:transparent!important;border:0!important}
#startup-model-status p{margin:0!important;font-size:12px!important;line-height:1.6!important;color:#65737d!important}
#huiji-navigation{border:0!important;padding:0!important;background:transparent!important}
#huiji-navigation>.tab-wrapper{background:transparent!important}
#huiji-navigation>.tab-wrapper>[role=tablist],#huiji-navigation>[role=tablist]{
 gap:4px!important;align-items:center!important;min-height:48px!important;background:#fff!important;
 border:1px solid #e1e5e8!important;border-radius:10px!important;padding:4px!important;margin:0 0 24px!important;
}
#huiji-navigation>.tab-wrapper>[role=tablist] button,#huiji-navigation>[role=tablist] button{
 padding:10px 20px!important;min-height:38px!important;white-space:nowrap!important;border:0!important;
 border-radius:6px!important;color:#53616b!important;font-size:14px!important;font-weight:400!important;margin:0!important;
}
#huiji-navigation>.tab-wrapper>[role=tablist] button.selected,#huiji-navigation>[role=tablist] button.selected{
 background:#edf4f1!important;color:#245d50!important;font-weight:600!important;box-shadow:none!important;
}
.tabitem{min-width:0!important;padding:0!important;border:0!important;background:transparent!important}
[role=tablist]{gap:4px!important;border-bottom:1px solid #e1e5e8!important;padding:0 0 8px!important;margin-bottom:16px!important}
[role=tablist] button{font-size:14px!important;line-height:1.5!important;border-radius:6px!important;padding:8px 12px!important;color:#5d6b75!important}
[role=tablist] button.selected{color:#245d50!important;background:#edf4f1!important;font-weight:500!important}
.page-heading{margin:0 0 20px}
.eyebrow{display:block;font-size:12px;font-weight:400;letter-spacing:0;color:#63746d;margin-bottom:8px}
.page-heading h1{font-size:24px!important;line-height:1.4!important;font-weight:600!important;color:#23352e!important;margin:0 0 8px!important;letter-spacing:0}
.page-heading p{font-size:14px!important;color:#627079!important;line-height:1.7!important;margin:0!important}
.workspace-shell{gap:24px!important;align-items:flex-start!important;min-width:0!important}
.workspace-controls,.workspace-result{box-sizing:border-box!important;min-width:0!important;background:#fff!important;border:1px solid #e0e5e8!important;border-radius:12px!important;padding:24px!important;gap:16px!important;box-shadow:none!important}
.panel-title{display:flex;align-items:center;gap:8px;margin-bottom:4px;flex-wrap:wrap}
.panel-title h3{font-size:16px!important;font-weight:600!important;margin:0!important;color:#283a33!important}
.step-number{display:grid;place-items:center;width:24px;height:24px;border-radius:6px;background:#eff3f1;color:#4a6d5f;font-size:12px;font-weight:500;font-variant-numeric:tabular-nums}
.panel-caption{margin-left:auto;font-size:12px;color:#66747d}
.block{border-radius:8px!important;box-shadow:none!important;min-width:0!important}
.block>label,.block>label>span,[data-testid=block-label]{background:transparent!important;border:0!important;box-shadow:none!important;color:#53616b!important;font-weight:500!important}
.form{border:0!important;background:transparent!important;box-shadow:none!important;gap:16px!important}
.block:has(>.html-container){padding:0!important}
.gradio-container .html-container{padding:0!important}
.gradio-container label.selected{background:#edf4f0!important;color:#315b49!important;border-color:#a7beb0!important;box-shadow:none!important}
.gradio-container label.selected span{color:#315b49!important}
.gradio-container input[type=radio],.gradio-container input[type=checkbox]{accent-color:#29665a!important}
#meeting-input-audio .audio-container:has(button[aria-dropeffect]){min-height:160px!important;height:160px!important}
#meeting-input-audio button[aria-dropeffect]{min-height:120px!important}

.gradio-container [data-testid=block-info],.gradio-container [data-testid=block-label] span,.gradio-container .label-wrap{background:transparent!important;box-shadow:none!important;border:0!important;color:#53616b!important;font-size:13px!important;font-weight:500!important}
button.primary{background:#29665a!important;border-color:#29665a!important;color:#fff!important;box-shadow:none!important;font-weight:500!important;min-height:44px!important;border-radius:8px!important}
button.primary:hover{background:#20554b!important;border-color:#20554b!important}
button.secondary{background:#fff!important;color:#42515b!important;border-color:#d7dde1!important;box-shadow:none!important;border-radius:8px!important;min-height:36px!important}
button.secondary:hover{background:#f3f5f6!important}
button{transition:background-color .15s ease,border-color .15s ease,color .15s ease!important}
button:focus-visible,[role=tab]:focus-visible{outline:2px solid #397b68!important;outline-offset:3px!important}
input,textarea{font-size:14px!important}
input:focus,textarea:focus{border-color:#397b68!important;box-shadow:0 0 0 2px #397b681a!important}
textarea{line-height:1.8!important;scrollbar-width:thin}
.muted-note,.muted-note p{font-size:12px!important;line-height:1.8!important;color:#66747d!important;margin:0!important}
.processing-summary{gap:16px!important;align-items:stretch!important}
.processing-summary .block{padding:0!important}
.processing-summary textarea{min-height:80px!important;max-height:160px!important;font-size:13px!important;line-height:1.75!important}
.status-panel textarea{color:#36564b!important;background:#f3f7f5!important}
.timing-panel textarea{color:#5c6973!important;background:#f7f8f9!important;font-variant-numeric:tabular-nums}
.draft-indicator{display:flex;align-items:center;gap:8px;font-size:12px;color:#846b3f;padding:4px 0}
.draft-indicator span{width:6px;height:6px;border-radius:50%;background:#a78549}
.home-intro{display:flex;align-items:center;justify-content:space-between;gap:24px;padding:4px 0 20px}
.home-intro h1{font-size:28px!important;line-height:1.4!important;font-weight:600!important;margin:0 0 8px!important;color:#23352e!important}
.home-intro p{font-size:14px;color:#627079;line-height:1.8;margin:0}
.home-illustration{display:none}
.home-actions{margin:0 0 24px!important;gap:12px!important}
.home-actions button{min-height:44px!important}
.stat-grid{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:16px;margin:0 0 24px}
.stat-card{background:#fff;border:1px solid #e0e5e8;border-radius:10px;padding:20px 24px;display:flex;align-items:center;justify-content:space-between;gap:16px;min-width:0}
.stat-card span{font-size:13px;color:#627079}
.stat-card strong{font-size:28px;line-height:1.3;font-weight:500;color:#284b3b;font-variant-numeric:tabular-nums}
.recent-panel{background:#fff;border:1px solid #e0e5e8;border-radius:12px;padding:4px 24px 12px}
.recent-heading{display:flex;justify-content:space-between;align-items:baseline;gap:16px;padding:16px 0 8px}
.recent-heading h3{font-size:16px;font-weight:600;color:#283a33;margin:0}
.recent-heading small{font-size:12px;color:#69767f}
.recent-row{display:flex;align-items:center;justify-content:space-between;gap:16px;padding:16px 0;border-bottom:1px solid #edf0f2;font-size:14px;color:#34444c}
.recent-row:last-child{border:0}
.recent-row small{display:block;margin-top:4px;font-size:12px;color:#67747d;font-variant-numeric:tabular-nums}
.recent-title{min-width:0;flex:1}
.recent-name{display:block;max-width:100%;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.tag{font-size:12px;color:#416452;background:#eef4f0;padding:4px 8px;border-radius:4px;white-space:nowrap}
.tag.pending{color:#836231;background:#faf4e8}
.empty-library{padding:32px 12px;color:#627079;text-align:center;font-size:14px;line-height:1.9}
.desktop-note{padding:16px 0;font-size:12px;color:#66747d;line-height:1.8}
.prose h2,.prose h3{color:#283a33!important;font-weight:600!important}
.minutes-preview{box-sizing:border-box!important;min-height:360px;max-height:740px;overflow:auto;padding:24px!important;border:1px solid #e1e5e8!important;border-radius:8px!important;background:#fff!important;scrollbar-width:thin;overflow-wrap:anywhere}
.minutes-preview .prose{font-size:15px!important;line-height:1.9!important;color:#34444c!important;max-width:840px!important;margin:0 auto!important}
.minutes-preview .minutes-preview{min-height:0!important;max-height:none!important;overflow:visible!important;padding:0!important;border:0!important;background:transparent!important}
#meeting-reader,#history-reader{border:0!important;padding:0!important}
#meeting-transcript textarea{min-height:420px!important}
.gradio-container .waveform-container{margin-bottom:20px!important}
.gradio-container .timestamps{margin-top:4px!important;min-height:28px!important;padding:2px 0!important;line-height:24px!important;overflow:visible!important;flex-shrink:0}
.gradio-container .timestamps time{display:inline-block;line-height:24px!important;white-space:nowrap;font-variant-numeric:tabular-nums}
.meeting-detail-scope{font-size:15px!important;color:#34444c!important;line-height:1.9!important}
.meeting-detail-scope h1{font-size:22px!important;font-weight:600!important;color:#253a31!important}
.meeting-detail-scope h2{margin:28px 0 16px!important;padding-bottom:8px!important;font-size:17px!important;font-weight:600!important;border-color:#e5e9ec!important}
.meeting-detail-scope h3{font-weight:600!important}
.meeting-detail-scope .detail-meta small,.meeting-detail-scope .asr-tag{font-size:12px!important;color:#66747d!important}
.meeting-detail-scope .detail-meta strong{font-size:14px!important;font-weight:500!important;font-variant-numeric:tabular-nums}
.meeting-detail-scope .detail-note{font-size:13px!important;color:#61707a!important;background:#f6f8f9!important;padding:12px 16px!important}
.meeting-detail-scope .detail-topic{border-color:#e1e6e9!important;padding:20px!important;border-radius:8px!important}
.meeting-detail-scope .asr-avatar{background:#edf3f0!important;color:#35614e!important;border-radius:6px!important}
.meeting-detail-scope .asr-text{color:#34444c!important;line-height:1.9!important}
.meeting-detail-scope .detail-seek{font-variant-numeric:tabular-nums;border-color:#d9e4de!important;min-width:64px}
.meeting-detail-scope .detail-copy{min-height:32px!important}
.meeting-detail-scope th,.meeting-detail-scope td{padding:12px 16px!important;border-color:#e1e6e9!important;font-size:14px!important}
.meeting-detail-scope th{background:#f5f7f8!important;color:#4f5f68!important}
.huiji-empty-report{display:flex;flex-direction:column;align-items:center;justify-content:center;min-height:280px;padding:40px 24px;text-align:center;border:1px dashed #dce3e1;border-radius:8px;background:#fafcfb}
.huiji-empty-report svg{width:40px;height:40px;color:#6c9280;margin-bottom:16px}
.huiji-empty-report h3{font-size:17px!important;color:#365447!important;margin:0 0 12px!important;font-weight:500!important}
.huiji-empty-report p{max-width:360px;margin:0!important;color:#65766d!important;font-size:14px!important;line-height:1.85!important}
@media(max-width:1000px){
 .gradio-container,.dark .gradio-container{padding:0 24px 24px!important}
 .workspace-shell{gap:16px!important}.workspace-controls,.workspace-result{padding:20px!important}
 .brand-name small{display:none}.panel-caption{margin-left:0}
 #huiji-navigation>.tab-wrapper>[role=tablist] button,#huiji-navigation>[role=tablist] button{padding:8px 12px!important}
}
@media(max-width:720px){
 .gradio-container,.dark .gradio-container{padding:0 16px 24px!important}
 .app-brand{padding:16px 0 12px}.brand-name{font-size:22px}.local-badge{font-size:11px}
 .page-heading h1,.home-intro h1{font-size:23px!important}.home-intro{padding:0 0 16px}
 .workspace-shell{display:flex!important;flex-direction:column!important;gap:16px!important}
 .workspace-shell>.workspace-controls,.workspace-shell>.workspace-result{width:100%!important;min-width:0!important;padding:16px!important}
 .home-actions{flex-wrap:wrap!important;gap:8px!important}.home-actions button{min-width:140px!important}
 .stat-grid{gap:8px}.stat-card{padding:16px 12px;display:block}.stat-card span{font-size:12px}.stat-card strong{display:block;margin-top:8px;font-size:24px}
 .recent-panel{padding:4px 16px 8px}.recent-heading small{display:none}.recent-row{font-size:13px;gap:8px}.tag{font-size:11px}
 .processing-summary{flex-wrap:wrap!important}.processing-summary>.block{min-width:140px!important}
 .minutes-preview{padding:16px!important;max-height:640px}.huiji-empty-report{min-height:220px;padding:24px 16px}
}
@media(prefers-reduced-motion:reduce){*,*:before,*:after{scroll-behavior:auto!important;transition:none!important;animation:none!important}}


/* 会记第二版：常驻导航和独立工作区。 */
body{background:#f2f4f5!important}
.gradio-container,.dark .gradio-container{max-width:none!important;padding:16px 32px 40px 252px!important;background:#f2f4f5!important}
.block:has(.app-brand){min-height:0!important;height:0!important;margin:0!important;padding:0!important}
.app-brand{position:fixed;z-index:20;left:0;top:0;width:220px;height:100px;padding:24px!important;background:#fff;border-right:1px solid #e0e5e3;align-items:center;justify-content:flex-start;gap:0}
.brand-lockup{gap:12px}.brand-icon{width:40px;height:40px;flex-basis:40px;border-radius:12px;font-size:24px}
.brand-name{font-size:25px!important;font-weight:600!important}.brand-name small{display:none!important}
.local-badge{position:fixed;left:24px;bottom:24px;z-index:22;max-width:176px;font-size:12px!important;color:#597367!important}
#startup-model-status{min-height:44px!important;display:flex;align-items:center;padding:0 0 16px!important;border-bottom:1px solid #dfe5e2!important;margin:0 0 8px!important}
#startup-model-status p{font-size:12px!important;color:#63746d!important}
#huiji-navigation{display:block!important;min-width:0!important}
#huiji-navigation>.tab-wrapper{position:fixed!important;display:block!important;z-index:19;left:0;top:100px;bottom:0;width:220px;height:calc(100vh - 100px)!important;padding:12px 16px 80px!important;background:#fff!important;border-right:1px solid #e0e5e3!important;overflow-y:auto!important;overflow-x:hidden!important;scrollbar-width:thin;box-sizing:border-box}
#huiji-navigation>.tab-wrapper>.tab-container.visually-hidden{width:8px!important;gap:0!important;overflow:hidden!important}
#huiji-navigation>.tab-wrapper>.tab-container.visually-hidden button{width:1px!important;min-width:1px!important;max-width:1px!important;padding:0!important;margin:0!important;font-size:0!important;overflow:hidden!important}
#huiji-navigation>.tab-wrapper>[role=tablist]{display:flex!important;flex-direction:column!important;align-items:stretch!important;gap:8px!important;width:100%!important;min-height:0!important;padding:0!important;margin:0!important;border:0!important;border-radius:0!important;background:transparent!important;overflow:visible!important}
#huiji-navigation>.tab-wrapper>[role=tablist] button{display:flex!important;align-items:center!important;justify-content:flex-start!important;gap:12px!important;flex:0 0 auto!important;width:100%!important;min-height:44px!important;padding:12px 16px!important;margin:0!important;font-size:14px!important;font-weight:400!important;border:0!important;border-radius:8px!important;color:#62716b!important;background:transparent!important;text-align:left!important;box-shadow:none!important}
#huiji-navigation>.tab-wrapper>[role=tablist] button:before{content:'';display:block;flex:0 0 18px;width:18px;height:18px;background:currentColor;mask:var(--nav-icon) center/contain no-repeat;-webkit-mask:var(--nav-icon) center/contain no-repeat}
#huiji-navigation>.tab-wrapper>[role=tablist] button:hover{background:#f3f6f4!important;color:#315c48!important}
#huiji-navigation>.tab-wrapper>[role=tablist] button.selected{background:#e8f1eb!important;color:#24583e!important;font-weight:600!important;box-shadow:inset 3px 0 #357355!important}
#huiji-navigation>.tab-wrapper>[role=tablist] button:after{display:none!important}
#huiji-navigation>.tab-wrapper>[role=tablist] button:nth-of-type(5){margin-top:24px!important}
#huiji-navigation>.tab-wrapper .overflow-menu{margin-top:8px!important}
.home-intro{display:flex;align-items:center;justify-content:space-between;gap:24px;padding:28px!important;margin-bottom:20px;border:1px solid #dce6df;border-radius:16px;background:#eaf1eb;min-height:180px}
.home-intro .eyebrow{font-size:12px;color:#5a7965;margin-bottom:12px}
.home-intro h1{font-size:30px!important;line-height:1.4!important;color:#254b35!important;margin:0 0 12px!important;font-weight:500!important}
.home-intro p{max-width:460px;font-size:14px;line-height:1.85;color:#607366}
.home-route{flex:0 0 260px;display:grid;grid-template-columns:1fr 24px 1fr 24px 1fr;gap:4px;align-items:center;text-align:center}
.home-route .route-node{display:flex;flex-direction:column;align-items:center;gap:12px;color:#4a6a56;font-size:12px}
.route-node svg{width:40px;height:40px;background:#f8fbf8;border:1px solid #ceddd1;border-radius:10px;padding:10px;color:#3d7150}
.route-arrow{color:#a0b4a5;font-size:16px}
.home-actions{justify-content:flex-start!important;gap:12px!important;margin-bottom:24px!important}
.home-actions button{flex:0 1 auto!important;min-width:140px!important;min-height:42px!important;padding:10px 20px!important;font-size:13px!important}
.home-actions button.primary{min-width:180px!important}
.stat-grid{gap:16px!important;margin-bottom:24px!important}
.stat-card{position:relative;display:flex;flex-direction:column;align-items:flex-start;justify-content:center;gap:12px;padding:20px 24px;border-radius:12px;border:1px solid #dee5e1;background:#fff;min-height:120px}
.stat-card span{font-size:13px;color:#68796e}.stat-card strong{font-size:34px;font-weight:500;color:#294c37;line-height:1.2;font-variant-numeric:tabular-nums}
.stat-card:first-child{background:#2c523e;border-color:#2c523e}.stat-card:first-child span{color:#c7d8ca}.stat-card:first-child strong{color:#fff}
.recent-panel{padding:8px 24px 12px;border-color:#dee5e1;border-radius:12px}
.recent-heading{padding:16px 0!important;margin-bottom:4px;border-bottom:1px solid #e8ede9}
.recent-heading h3{font-size:16px;font-weight:600}.recent-heading small{font-size:12px}
.recent-row{gap:16px;padding:16px 0;min-height:76px}
.recent-number{display:grid;place-items:center;flex:0 0 36px;width:36px;height:36px;border:1px solid #e4eae5;border-radius:8px;color:#789080;font-size:12px;font-variant-numeric:tabular-nums;background:#f8faf8}
.recent-row small{margin-top:6px;font-size:12px}.tag{padding:4px 8px;font-size:11px}
.desktop-note{font-size:12px;line-height:1.8;color:#79867d}
.page-heading{padding:4px 0 4px!important;margin-bottom:20px!important}
.page-heading .eyebrow{margin-bottom:8px;color:#718375;font-size:12px}
.page-heading h1{font-size:28px!important;font-weight:500!important;color:#243d2f!important}
.page-heading p{font-size:13px!important;color:#6c7d71!important}
.workspace-shell{gap:20px!important}.workspace-controls,.workspace-result{padding:20px!important;border-radius:12px!important;border-color:#dfe6e1!important}
.workspace-controls{border-top:3px solid #7b9b83!important}.workspace-result{border-top:3px solid #d3dfd5!important}
.panel-title{padding-bottom:12px!important;margin-bottom:0!important;border-bottom:1px solid #e8ede9;min-height:40px}
.step-number{background:#eaf1eb!important;color:#4d7759!important}
.workspace-result .processing-summary{border:1px solid #e4ebe6;background:#f8faf8;border-radius:8px;padding:12px!important}
.processing-summary textarea{background:transparent!important;border:0!important;box-shadow:none!important;min-height:72px!important}
.huiji-empty-report{background:#f8faf8!important;border-style:solid!important;min-height:260px!important}
.meeting-detail-scope h2{border-left:3px solid #71947a!important;padding-left:12px!important}
@media(min-width:1600px){.gradio-container,.dark .gradio-container{padding-right:48px!important;padding-left:268px!important}.home-intro{padding:32px!important}}
@media(max-width:1100px) and (min-width:901px){
 .gradio-container,.dark .gradio-container{padding-left:212px!important;padding-right:20px!important}
 .app-brand,#huiji-navigation>.tab-wrapper{width:188px!important}
 .app-brand{padding:20px!important}.local-badge{left:20px!important}
 #huiji-navigation>.tab-wrapper{padding:12px 12px 80px!important}
 #huiji-navigation>.tab-wrapper>[role=tablist] button{padding:12px!important;gap:8px!important;font-size:13px!important}
 .home-intro{padding:24px!important;min-height:160px}.home-intro h1{font-size:26px!important}.home-route{flex-basis:220px}
 .workspace-shell{gap:16px!important}.workspace-controls,.workspace-result{padding:16px!important}
}
@media(max-width:900px){
 .gradio-container,.dark .gradio-container{padding:0 20px 24px!important}
 .block:has(.app-brand){height:auto!important;min-height:auto!important}
 .app-brand{position:static!important;width:100%!important;height:auto!important;padding:20px 0 12px!important;background:transparent!important;border:0!important;justify-content:space-between}
 .local-badge{position:static!important;font-size:11px!important}.brand-icon{width:36px;height:36px;flex-basis:36px}.brand-name{font-size:23px!important}
 #startup-model-status{min-height:32px!important;padding-bottom:8px!important;margin-bottom:8px!important}
 #huiji-navigation>.tab-wrapper{position:static!important;width:100%!important;height:auto!important;padding:0!important;border:0!important;background:transparent!important;overflow:visible!important}
 #huiji-navigation>.tab-wrapper>.tab-container.visually-hidden{width:auto!important}
 #huiji-navigation>.tab-wrapper>.tab-container.visually-hidden button{width:auto!important;max-width:none!important;min-width:0!important;padding:8px 12px!important;font-size:13px!important}
 #huiji-navigation>.tab-wrapper>[role=tablist]{flex-direction:row!important;gap:4px!important;padding:4px!important;margin-bottom:20px!important;border:1px solid #dfe5e1!important;border-radius:8px!important;background:#fff!important}
 #huiji-navigation>.tab-wrapper>[role=tablist] button{width:auto!important;min-height:36px!important;padding:8px 12px!important;font-size:13px!important;gap:0!important;justify-content:center!important}
 #huiji-navigation>.tab-wrapper>[role=tablist] button:before{display:none!important}
 #huiji-navigation>.tab-wrapper>[role=tablist] button:nth-of-type(5){margin-top:0!important}
 #huiji-navigation>.tab-wrapper>[role=tablist] button.selected{box-shadow:none!important}
 .home-intro{min-height:0;padding:24px!important;align-items:flex-start}.home-intro h1{font-size:25px!important}.home-route{display:none}
 .workspace-shell{flex-direction:column!important}.workspace-controls,.workspace-result{width:100%!important;min-width:0!important}
}
@media(max-width:600px){
 .gradio-container,.dark .gradio-container{padding:0 16px 24px!important}
 .home-intro{padding:20px!important}.home-intro h1{font-size:23px!important}
 .stat-grid{gap:8px!important}.stat-card{padding:16px 12px;min-height:108px;gap:12px}.stat-card strong{font-size:28px}.stat-card span{font-size:11px}
 .recent-number{display:none}.recent-panel{padding:4px 16px 8px}.home-actions{gap:8px!important}.home-actions button{flex:1 1 140px!important;padding:10px 12px!important}
}
@media(min-width:901px) and (max-height:560px){.local-badge{display:none!important}}

#huiji-navigation>.tab-wrapper>[role=tablist] button:nth-of-type(1){--nav-icon:url("data:image/svg+xml,%3Csvg%20xmlns%3D%22http%3A%2F%2Fwww.w3.org%2F2000%2Fsvg%22%20viewBox%3D%220%200%2024%2024%22%20fill%3D%22none%22%20stroke%3D%22black%22%20stroke-width%3D%221.5%22%20stroke-linecap%3D%22round%22%20stroke-linejoin%3D%22round%22%3E%3Cpath%20d%3D%22m3%2010%209-7%209%207v10H3Z%22%2F%3E%3Cpath%20d%3D%22M9%2020v-7h6v7%22%2F%3E%3C%2Fsvg%3E")}

#huiji-navigation>.tab-wrapper>[role=tablist] button:nth-of-type(2){--nav-icon:url("data:image/svg+xml,%3Csvg%20xmlns%3D%22http%3A%2F%2Fwww.w3.org%2F2000%2Fsvg%22%20viewBox%3D%220%200%2024%2024%22%20fill%3D%22none%22%20stroke%3D%22black%22%20stroke-width%3D%221.5%22%20stroke-linecap%3D%22round%22%20stroke-linejoin%3D%22round%22%3E%3Crect%20x%3D%228%22%20y%3D%223%22%20width%3D%228%22%20height%3D%2212%22%20rx%3D%224%22%2F%3E%3Cpath%20d%3D%22M5%2010v2a7%207%200%200%200%2014%200v-2M12%2019v3M8%2022h8%22%2F%3E%3C%2Fsvg%3E")}

#huiji-navigation>.tab-wrapper>[role=tablist] button:nth-of-type(3){--nav-icon:url("data:image/svg+xml,%3Csvg%20xmlns%3D%22http%3A%2F%2Fwww.w3.org%2F2000%2Fsvg%22%20viewBox%3D%220%200%2024%2024%22%20fill%3D%22none%22%20stroke%3D%22black%22%20stroke-width%3D%221.5%22%20stroke-linecap%3D%22round%22%20stroke-linejoin%3D%22round%22%3E%3Crect%20x%3D%224%22%20y%3D%223%22%20width%3D%2216%22%20height%3D%2218%22%20rx%3D%222%22%2F%3E%3Cpath%20d%3D%22M8%208h8M8%2012h8M8%2016h5%22%2F%3E%3C%2Fsvg%3E")}

#huiji-navigation>.tab-wrapper>[role=tablist] button:nth-of-type(4){--nav-icon:url("data:image/svg+xml,%3Csvg%20xmlns%3D%22http%3A%2F%2Fwww.w3.org%2F2000%2Fsvg%22%20viewBox%3D%220%200%2024%2024%22%20fill%3D%22none%22%20stroke%3D%22black%22%20stroke-width%3D%221.5%22%20stroke-linecap%3D%22round%22%20stroke-linejoin%3D%22round%22%3E%3Cpath%20d%3D%22M14%203H5v18h14V8ZM14%203v5h5M8%2012h8M8%2016h6%22%2F%3E%3C%2Fsvg%3E")}

#huiji-navigation>.tab-wrapper>[role=tablist] button:nth-of-type(5){--nav-icon:url("data:image/svg+xml,%3Csvg%20xmlns%3D%22http%3A%2F%2Fwww.w3.org%2F2000%2Fsvg%22%20viewBox%3D%220%200%2024%2024%22%20fill%3D%22none%22%20stroke%3D%22black%22%20stroke-width%3D%221.5%22%20stroke-linecap%3D%22round%22%20stroke-linejoin%3D%22round%22%3E%3Ccircle%20cx%3D%229%22%20cy%3D%228%22%20r%3D%223%22%2F%3E%3Cpath%20d%3D%22M3%2021v-3a6%206%200%200%201%2012%200v3M16%205a3%203%200%200%201%200%206M18%2015a5%205%200%200%201%203%205%22%2F%3E%3C%2Fsvg%3E")}

#huiji-navigation>.tab-wrapper>[role=tablist] button:nth-of-type(6){--nav-icon:url("data:image/svg+xml,%3Csvg%20xmlns%3D%22http%3A%2F%2Fwww.w3.org%2F2000%2Fsvg%22%20viewBox%3D%220%200%2024%2024%22%20fill%3D%22none%22%20stroke%3D%22black%22%20stroke-width%3D%221.5%22%20stroke-linecap%3D%22round%22%20stroke-linejoin%3D%22round%22%3E%3Cpath%20d%3D%22M4%207h16M4%2017h16%22%2F%3E%3Ccircle%20cx%3D%229%22%20cy%3D%227%22%20r%3D%223%22%20fill%3D%22white%22%2F%3E%3Ccircle%20cx%3D%2215%22%20cy%3D%2217%22%20r%3D%223%22%20fill%3D%22white%22%2F%3E%3C%2Fsvg%3E")}
'''

def dashboard_html(records,people,pending):
    cards=''.join('<div class="stat-card"><span>'+label+'</span><strong>'+str(count)+'</strong></div>' for label,count in [('会议记录',len(records)),('已登记人员',people),('未完成会议',pending)])
    recent=''
    for index,r in enumerate(records[:6],1):
        stale=bool(r.get('minutes_stale'));label='纪要待更新' if stale else '纪要已保存' if r.get('minutes') else '文字已保存'
        recent+='<div class="recent-row"><span class="recent-number">'+str(index).zfill(2)+'</span><div class="recent-title"><span class="recent-name" title="'+escape(r['title'],quote=True)+'">'+escape(short_title(r['title']))+'</span><small>'+escape(r['updated'][:16].replace('T',' '))+'</small></div><span class="tag'+(' pending' if stale else '')+'">'+label+'</span></div>'
    return '<div class="stat-grid">'+cards+'</div><div class="recent-panel"><div class="recent-heading"><h3>最近的会议</h3><small>到“会议记录”中打开、修订与重新生成</small></div>'+(recent or '<div class="empty-library">会议记录从这里开始。<br>新建一场会议，上传或录制第一段音频。</div>')+'</div><div class="desktop-note">录音、文字与纪要保存在本地，历史修订可回查。自动纪要为草稿，请核对姓名、任务和日期后使用。</div>'

def refresh_dashboard():
    from voiceprint_core import list_profiles
    return dashboard_html(History().list(),len(list_profiles()),len(pending_tasks()))

def build_home(gr):
    from desktop_white import refresh_library,library_html,LIBRARY_JS
    with gr.Tab('会议首页',id='home') as home_tab:
        gr.HTML('<div class="home-intro"><div><span class="eyebrow">我的工作空间</span><h1>把讨论，留在这里。</h1><p>录音、文字稿和会议纪要，在一处整理。</p></div></div>')
        with gr.Row(elem_classes=['home-actions']):
            for label,target in [('＋ 新建会议','新建会议'),('从文字整理纪要','会议纪要')]:
                button=gr.Button(label,variant='primary' if target=='新建会议' else 'secondary')
                button.click(fn=None,inputs=[],outputs=[],js="() => {const nav=document.querySelector('#huiji-navigation'); if(nav){const t=Array.from(nav.querySelectorAll('[role=tab]')).find(x=>x.textContent.trim()==="+repr(target)+"); if(t){t.click();window.scrollTo({top:0,behavior:'instant'});}}}",queue=False,api_name=False)
        with gr.Row(elem_id='white-library-tools'):
            status=gr.Radio(choices=['全部会议','已整理','待整理'],value='全部会议',show_label=False,container=False,elem_id='white-library-filter',scale=2,min_width=260)
            query=gr.Textbox(label='搜索会议',show_label=False,placeholder='搜索会议名称或文字内容',max_lines=1,elem_id='white-library-search',scale=2,min_width=180)
            refresh=gr.Button('刷新',size='sm',scale=0,min_width=64)
        table=gr.HTML(library_html([]),elem_id='white-library',js_on_load=LIBRARY_JS,apply_default_css=False)
        identifiers=gr.State([])
        note=gr.Markdown('正在读取本地会议…',elem_id='white-library-note')
        gr.HTML('<div class="white-dashboard-note">录音、文字与纪要保留在本地；使用 Linux 显卡时经局域网处理。自动纪要仍需核对姓名、任务和日期。</div>')
        for event in [refresh.click,query.submit,status.input,home_tab.select]:
            event(refresh_library,[query,status],[table,identifiers,note],concurrency_id='history_read',concurrency_limit=1,api_name=False,show_progress='hidden')
    return table,identifiers,note,query,status

from desktop_white import CSS as WHITE_CSS
CSS+=WHITE_CSS
