"""Offline contract checks. All Docker, AWS, network and host state are simulated."""
from pathlib import Path
import os,sqlite3,subprocess,tempfile,json,re
root=Path(__file__).resolve().parents[1]
os.chdir(root)
sha="a"*40
with tempfile.TemporaryDirectory() as tmp:
    d=Path(tmp)
    def stub(name,body):
        f=d/name
        f.write_text("#!/bin/bash\nset -eu\n"+body)
        f.chmod(0o700)
    env=dict(os.environ,PATH=tmp+":"+os.environ["PATH"],SHA=sha,GITHUB_REPOSITORY="Jalilfasith/Weekbook",MOCK=tmp,HOME=tmp)
    def run(path, *args, ok=True, **kwargs):
        result=subprocess.run(["bash",path,*args],env=env|kwargs,capture_output=True,text=True)
        assert (result.returncode==0)==ok,(result.stdout,result.stderr)
        return result.stdout
    stub("gh",'''if [[ $2 == */pulls ]]; then cat "$MOCK/pr"; else echo "$HEAD_SHA"; fi''')
    pr=dict(merged_at="yesterday",merge_commit_sha=sha,head=dict(ref="feature/demo",repo=dict(full_name=env["GITHUB_REPOSITORY"])),base=dict(ref="main",repo=dict(full_name=env["GITHUB_REPOSITORY"])))
    for case,tip,valid in [(pr,sha,True),(pr,"b"*40,False),(pr|dict(merged_at=None),sha,False),(pr|dict(head=dict(ref="feature/test",repo=dict(full_name="fork/x"))),sha,False),(pr|dict(head=pr["head"]|dict(ref="other")),sha,False)]:
        (d/"pr").write_text(json.dumps([case]))
        run("ops/eligible.sh",ok=valid,HEAD_SHA=tip)
    print("5 merge provenance tests passed")
    (d/"host.env").write_text("AWS_REGION=us-east-1\\nECR=test\\nWEB_PORT=8181\\nVOLUME=weekbook_journal\\n".replace("\\n","\n"))
    (d/"probe.sh").write_text('[[ ! -f "$MOCK/active" || $(cat "$MOCK/active") != test/weekbook || ! -f "$MOCK/fail" ]]')
    db=sqlite3.connect(d/"weeks.sqlite3")
    db.executescript("create table schema_migrations(version); insert into schema_migrations values(5); create table journal_weeks(week);insert into journal_weeks values(7);")
    db.close()
    (d/"compose.yaml").write_text("mock")
    stub("aws","echo test")
    stub("docker",'''case "$1" in
    compose)
      shift 7
      case "$1" in
        ps) echo service ;;
        config) echo '{"volumes":{"journal":{"name":"weekbook_journal"}}}' ;;
        up) echo "$REGISTRY" > "$MOCK/active"; echo "$REGISTRY" >> "$MOCK/changes" ;;
        pull|logs) : ;;
        *) exit 12 ;;
      esac ;;
    inspect) if [[ $3 == *Mounts* ]]; then echo weekbook_journal; else echo image; fi ;;
    image) if [[ "$*" == *revision* ]]; then echo "$SHA"; elif [[ "$*" == *weekbook.compose* ]]; then sha256sum "$MOCK/compose.yaml" | cut -c1-64; else echo image; fi ;;
    volume) echo "$MOCK" ;;
    login) cat >/dev/null ;;
    tag) : ;;
    *) exit 13 ;;
    esac''')
    host=(root/"ops/weekbook-release").read_text().replace("etc=/etc/weekbook","etc="+tmp).replace("state=/var/lib/weekbook-release","state="+tmp+"/state")
    host=re.sub("^export PATH=.*$","",host,flags=re.M)
    (d/"host").write_text(host)
    run(d/"host","rehearse",sha)
    assert not (d/"active").exists()
    (d/"fail").touch()
    output=run(d/"host","deploy",sha,ok=False)
    assert "Previous images restored" in output,output
    assert (d/"changes").read_text().splitlines()==["test/weekbook","weekbook-rollback"]
    assert sqlite3.connect(d/"state"/sha/"records.sqlite3").execute("select week from journal_weeks").fetchone()==(7,)
    (d/"fail").unlink()
    new="b"*40
    run(d/"host","deploy",new,SHA=new)
    run(d/"host","rollback",sha,ok=False)
    run(d/"host","rollback",new)
    assert (d/"active").read_text().strip()=="weekbook-rollback"
    print("Rehearsal, failed health rollback, SQLite backup, deployment, stale refusal and explicit rollback passed")
