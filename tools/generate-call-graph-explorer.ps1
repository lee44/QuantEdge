param(
    [string]$Database = '.code-review-graph/graph.db',
    [string]$Output = 'docs/call-graph-explorer.html'
)

$ErrorActionPreference = 'Stop'
$dbPath = [IO.Path]::GetFullPath($Database)
$outPath = [IO.Path]::GetFullPath($Output)
New-Item -ItemType Directory -Force -Path ([IO.Path]::GetDirectoryName($outPath)) | Out-Null

function Invoke-SqlJson([string]$Query) {
    $json = & sqlite3 -json $dbPath $Query
    if ($LASTEXITCODE -ne 0) { throw "sqlite3 failed" }
    if (-not $json) { return @() }
    $parsed = $json -join "`n" | ConvertFrom-Json
    if ($parsed -is [array]) { return $parsed }
    if ($parsed -is [PSCustomObject] -and $null -ne $parsed.value) { return @($parsed.value) }
    return @($parsed)
}

$nodes = Invoke-SqlJson "SELECT id,kind,name,qualified_name,file_path,line_start,line_end,language,params,return_type,docstring,signature,community_id FROM nodes WHERE kind IN ('Function','Class','Test');"
$edges = Invoke-SqlJson "SELECT source_qualified,target_qualified,file_path,line,confidence,confidence_tier,target_resolution FROM edges WHERE kind='CALLS';"
$flows = Invoke-SqlJson "SELECT id,name,entry_point_id,depth,node_count,file_count,criticality,path_json FROM flows ORDER BY criticality DESC;"
$payload = @{ nodes = $nodes; edges = $edges; flows = $flows; generated = (Get-Date).ToUniversalTime().ToString('o') } | ConvertTo-Json -Depth 20 -Compress

$html = @'
<!doctype html><html><head><meta charset="utf-8"><title>QuantEdge Call Graph Explorer</title>
<style>
body{margin:0;background:#10151d;color:#e6edf3;font:14px system-ui;display:grid;grid-template-columns:330px 1fr;height:100vh}aside{border-right:1px solid #303946;padding:18px;overflow:auto}main{padding:22px;overflow:auto}input,select{width:100%;box-sizing:border-box;background:#18212d;color:#fff;border:1px solid #465365;border-radius:6px;padding:9px;margin:6px 0 12px}button{background:#2563eb;color:white;border:0;border-radius:5px;padding:8px;margin:3px;cursor:pointer}.muted{color:#93a4b8}.card{background:#17202b;border:1px solid #303946;border-radius:8px;padding:14px;margin:10px 0}.node{border-left:3px solid #38bdf8;padding:8px 12px;margin:7px 0;background:#182532;border-radius:5px}.node a{color:#7dd3fc;cursor:pointer}.flow{cursor:pointer;padding:8px;border-bottom:1px solid #293442}.flow:hover{background:#1b2938}.tag{font-size:11px;color:#a5b4fc}.call{margin-left:28px;border-left:2px solid #334155;padding-left:12px}.warn{color:#fbbf24}.source{font-family:ui-monospace,monospace;color:#a7f3d0;font-size:12px;overflow-wrap:anywhere}.stats{display:grid;grid-template-columns:repeat(3,1fr);gap:8px}.stat{background:#18212d;padding:12px;border-radius:6px}.diagram{display:flex;flex-direction:column;align-items:stretch;gap:0;margin:14px 0;max-width:1000px}.step{box-sizing:border-box;background:#213449;border:2px solid #38bdf8;border-radius:7px;padding:12px;width:100%;min-width:0;max-width:none;overflow-wrap:anywhere;word-break:break-word}.arrow{color:#7dd3fc;font-size:18px;text-align:center;height:28px;line-height:28px}
</style></head><body><aside><h2>QuantEdge</h2><div class="muted">Call Graph Explorer</div><input id="search" placeholder="Search functions, files..." oninput="search()"><label>Entry flows</label><select id="flowSelect" onchange="showFlow(this.value)"><option value="">Choose a flow...</option></select><div id="flowList"></div></aside><main><div id="content"><h1>How the app works</h1><p>Choose an entry flow or search for a function. Expand each call to follow execution.</p></div></main>
<script>const DATA=__DATA__;const byName=new Map(DATA.nodes.map(n=>[n.qualified_name,n]));const byId=new Map(DATA.nodes.map(n=>[n.id,n]));const calls=new Map();for(const e of DATA.edges){if(!calls.has(e.source_qualified))calls.set(e.source_qualified,[]);calls.get(e.source_qualified).push(e)}
const esc=s=>String(s??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
function label(n){return `<b>${esc(n.name)}</b> <span class="tag">${esc(n.kind)}</span><br><span class="source">${esc(n.file_path)}:${n.line_start||''}</span>`}
function renderNode(q,seen=new Set(),depth=0){const n=byName.get(q);if(!n)return `<div class="node warn">${esc(q)} <small>(unresolved/dynamic call)</small></div>`;if(seen.has(q))return `<div class="node">cycle: ${label(n)}</div>`;const next=new Set(seen);next.add(q);const children=(calls.get(q)||[]).slice().sort((a,b)=>a.line-b.line);return `<div class="node">${label(n)}${children.length?`<details ${depth<1?'open':''}><summary>${children.length} calls</summary><div class="call">${children.map(e=>`<div class="card"><span class="tag">line ${e.line} - ${esc(e.target_resolution||'unresolved')}</span>${renderNode(e.target_qualified,next,depth+1)}</div>`).join('')}</div></details>`:''}</div>`}
function diagram(f){let ids=[];try{ids=JSON.parse(f.path_json)}catch{};const steps=ids.map(id=>byId.get(Number(id))).filter(Boolean);return `<h2>Execution sequence</h2><div class="diagram">${steps.map((n,i)=>`${i?'<div class="arrow">v</div>':''}<div class="step"><span class="tag">Step ${i+1}</span><br>${label(n)}</div>`).join('')}</div>`}
function showFlow(id){const f=DATA.flows.find(x=>String(x.id)===String(id));if(!f)return;const entry=byId.get(Number(f.entry_point_id));document.getElementById('content').innerHTML=`<h1>${esc(f.name)}</h1><p class="muted">${f.node_count} functions - ${f.file_count} files - criticality ${Number(f.criticality).toFixed(2)}</p>${diagram(f)}<h2>Detailed calls</h2><div class="card">${entry?renderNode(entry.qualified_name):'<span class="warn">Entry point not resolved</span>'}</div>`}
function group(f){const n=byId.get(Number(f.entry_point_id));const p=(n?.file_path||'').replaceAll('\\','/');if(p.includes('/frontend/app/'))return 'Pages';if(p.includes('/backend/app/api/'))return 'API endpoints';if(p.includes('/backend/workers/'))return 'Workers';if(p.includes('/backend/tests/'))return 'Tests';return 'Application and lifecycle'}
function search(){const q=document.getElementById('search').value.toLowerCase();if(!q)return;const hits=DATA.nodes.filter(n=>(n.name+' '+n.qualified_name+' '+n.file_path).toLowerCase().includes(q)).slice(0,80);document.getElementById('content').innerHTML=`<h1>Search results</h1><p class="muted">${hits.length} shown</p>${hits.map(n=>`<div class="card"><a onclick="showNode('${esc(n.qualified_name).replaceAll("'","\\'")}')">${label(n)}</a></div>`).join('')}`}
function showNode(q){const n=byName.get(q);if(n)document.getElementById('content').innerHTML=`<h1>${esc(n.name)}</h1>${renderNode(q)}`}
const sel=document.getElementById('flowSelect'),list=document.getElementById('flowList');const groups={};for(const f of DATA.flows){(groups[group(f)]??=[]).push(f)}for(const g of ['Pages','API endpoints','Workers','Tests','Application and lifecycle']){if(!groups[g])continue;const h=document.createElement('h3');h.textContent=g;list.appendChild(h);for(const f of groups[g]){const o=document.createElement('option');o.value=f.id;o.textContent=`${g}: ${f.name} (${f.node_count})`;sel.appendChild(o);const d=document.createElement('div');d.className='flow';d.textContent=`${f.name} - ${f.node_count} functions`;d.onclick=()=>{sel.value=f.id;showFlow(f.id)};list.appendChild(d)}}
document.getElementById('content').innerHTML=`<h1>QuantEdge call graph</h1><div class="stats"><div class="stat">${DATA.nodes.length}<br><span class="muted">symbols</span></div><div class="stat">${DATA.edges.length}<br><span class="muted">call edges</span></div><div class="stat">${DATA.flows.length}<br><span class="muted">entry flows</span></div></div><div class="card"><p>Start with a flow on the left. Each box is a function. Expand calls to trace the next layer. Yellow entries are calls the static analyzer could not bind to one exact function.</p></div>`;</script></body></html>
'@
$html = $html.Replace('__DATA__', $payload)
[IO.File]::WriteAllText($outPath, $html, [Text.UTF8Encoding]::new($false))
Write-Output "Generated $outPath"
