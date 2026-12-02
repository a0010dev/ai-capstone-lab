import asyncio,csv,hashlib,json,shutil
from pathlib import Path
from evals import judge,labeling
from dotenv import load_dotenv
root=Path('/workspaces/ai-capstone-lab');folder=root/'submissions/evaluation-q3/quality-judge-05'
manifest=json.loads((folder/'manifest.json').read_text())
for name,h in manifest['source_sha256'].items():
    assert hashlib.sha256(Path(name).read_bytes()).hexdigest()==h,name
run=labeling.load_run(labeling.DEFAULT_RUN)
label_path=labeling.default_label_path(run)
cases=judge.build_cases(run,labeling.read_labels(label_path,run),judge.read_contract(run))
known={json.loads(p.read_text())['response_id']:p for p in folder.glob('*-repeat1.json')}
missing=[c for c in cases if c['response_id'] not in known]
assert len(known)==49 and len(missing)==5
for c in cases:
    if c['response_id'] in known:
        r=json.loads(known[c['response_id']].read_text())
        assert r['evidence_hash']==c['evidence_hash'] and r['human_label']==c['human_label']
load_dotenv(root/'.env')
stage=folder/'continuation-01'
prompt=judge.prepare_output(stage,run,label_path,root/'evals/judge_prompt_v2.txt',missing,model=manifest['model'],repeats=1,concurrency=2)
asyncio.run(judge.evaluate(missing,output=stage,model=manifest['model'],prompt=prompt,concurrency=2))
for c in missing:
    name=c['response_id'].replace(':','-')+'-repeat1.json'
    assert not (folder/name).exists()
    shutil.copyfile(stage/name,folder/name)
records=[json.loads((folder/(c['response_id'].replace(':','-')+'-repeat1.json')).read_text()) for c in cases]
summary=judge.summarize(records);judge.save(folder/'summary.json',summary)
fields=['response_id','repeat','method','human_label','judge_label','agrees','failure_category','reasoning','answer_quotes_json','quote_checks_json','minor_issues_json','error_json']
with (folder/'comparison.csv').open('w',encoding='utf-8',newline='') as stream:
    writer=csv.DictWriter(stream,fieldnames=fields);writer.writeheader()
    for r in records:
        v=r.get('verdict',{})
        writer.writerow(dict(response_id=r['response_id'],repeat=r['repeat'],method=r['method'],human_label=r['human_label'],judge_label=v.get('label',''),agrees=r.get('agrees',''),failure_category=v.get('failure_category') or '',reasoning=v.get('reasoning',''),answer_quotes_json=json.dumps(v.get('answer_quotes',[]),ensure_ascii=False),quote_checks_json=json.dumps(r.get('quote_checks',[]),ensure_ascii=False),minor_issues_json=json.dumps(v.get('minor_issues',[]),ensure_ascii=False),error_json=json.dumps(r.get('error'),ensure_ascii=False)))
judge.save(folder/'continuation.json',dict(reason='Initial process unavailable before aggregate export; 49 checkpoint records preserved unchanged.',preserved_response_ids=list(known),continued_response_ids=[c['response_id'] for c in missing],continuation_folder='continuation-01',source_hashes_verified=True,cost_note='Prior uncollected in-flight attempts may incur usage not present in saved records.'))
print(json.dumps(summary,indent=2))
