"""Read-only Docker ownership gate regressions; no command reaches a real Docker engine."""
from pathlib import Path
from subprocess import CompletedProcess
from types import SimpleNamespace
import json

import pytest

from parity.docker_ownership import PROJECT, CONFIG, WORKDIR, VOLUME, OWNER, owner_for
from parity.dockersites import Servers
from parity.errors import EnvError

SITE="pilot-grocy"
SCOPE="parity-bugs-"+SITE
VOL=SCOPE+"_grocy-config"
CID="a"*64
TOKEN="PARITY_PILOT_GROCY_TOKEN"
PASSWORD="PARITY_PILOT_GROCY_PASSWORD"


class FakeDocker:
    def __init__(self, root, *, foreign=False, orphan=False, owned=True, exists=True):
        self.root=root
        self.remote=False
        self.foreign=foreign
        self.orphan=orphan
        self.owned=owned
        self.exists=exists
        self.calls=[]
        self.cfg={"name":SCOPE,"services":{"grocy":{"ports":[{"host_ip":"127.0.0.1","published":"9310","protocol":"tcp"}]}},
                  "volumes":{"grocy-config":{"name":VOL}}}

    def __call__(self,args,**kwargs):
        self.calls.append(tuple(args))
        self.last_env=kwargs["env"]
        if args[1]=="info":
            out="fake engine"
        elif args[1:3]==["context","show"]:
            out="fake-local"
        elif args[1:3]==["context","inspect"]:
            out="ssh://remote" if self.remote else "npipe:////./pipe/dockerDesktopLinuxEngine"
        elif args[1:3]==["network","ls"]:
            out=""
        elif args[1:3]==["compose","-f"] and "config" in args:
            out=json.dumps(self.cfg)
        elif args[1:3]==["container","ls"]:
            out=CID if self.exists and not self.orphan else ""
        elif args[1:3]==["container","inspect"]:
            folder=(self.root.parent/"foreign" if self.foreign else self.root)/"docker"/SITE
            out=json.dumps({"id":CID,"name":"/"+SCOPE+"-grocy-1","running":not self.orphan,
                            "labels":{PROJECT:SCOPE,WORKDIR:str(folder),CONFIG:str(folder/"compose.yml")},
                            "mounts":[{"Type":"volume","Name":VOL}],
                            "ports":{"80/tcp":[{"HostIp":"127.0.0.1","HostPort":"9310"}]}})
        elif args[1:3]==["volume","ls"]:
            out=(SCOPE+"_orphan" if self.orphan else VOL) if self.exists else ""
        elif args[1:3]==["volume","inspect"]:
            labels={PROJECT:SCOPE,VOLUME:"grocy-config"}
            if self.owned:
                labels[OWNER]=owner_for(self.root)
            out=json.dumps({"name":VOL,"labels":labels})
        elif args[1:3]==["compose","-f"]:
            out="simulated lifecycle call"
        else:
            raise AssertionError(args)
        return CompletedProcess(args,0,out,"")

    @property
    def mutations(self):
        return [a for a in self.calls if a[1:3]==("compose","-f") and any(c in a for c in ("down","up"))]


def make(tmp_path,monkeypatch,**flags):
    root=tmp_path/"isolated"
    cfg=root/"config"/SITE/"service.toml"
    compose=root/"docker"/SITE/"compose.yml"
    state=root/".parity"/"servers.env"
    for f in (cfg,compose,state):
        f.parent.mkdir(parents=True,exist_ok=True)
    cfg.write_text("mock fixture")
    compose.write_text("mock fixture")
    state.write_text(PASSWORD+"=synthetic-password\n"+TOKEN+"=synthetic-token\n")
    service=SimpleNamespace(name=SITE,fixture_adapter="",server=SimpleNamespace(url="http://127.0.0.1:9310"),
                            api=SimpleNamespace(token_env=TOKEN),account=SimpleNamespace(password_env=PASSWORD))
    docker=FakeDocker(root,**flags)
    server=Servers(root,state,root/".parity"/"sessions",lambda _:None,runner=docker)
    monkeypatch.setattr(server,"site",lambda _: (None,service))
    return server,docker,state


@pytest.mark.parametrize("method",["reset","down","up"])
def test_foreign_grocy_refuses_before_mutation(tmp_path,monkeypatch,method):
    server,docker,state=make(tmp_path,monkeypatch,foreign=True)
    before=state.read_bytes()
    with pytest.raises(EnvError,match="foreign or unknown checkout provenance.*No project or credentials changed"):
        getattr(server,method)(SITE)
    assert not docker.mutations and state.read_bytes()==before
    assert any(a[1:3]==("container","ls") and "-aq" in a for a in docker.calls)


def test_proven_owned_container_and_owned_volume_can_reset(tmp_path,monkeypatch):
    server,docker,state=make(tmp_path,monkeypatch)
    server.reset(SITE)
    assert len(docker.mutations)==1 and "--volumes" in docker.mutations[0]
    assert TOKEN not in state.read_text() and PASSWORD not in state.read_text()


@pytest.mark.parametrize("flags,why",[
    ({"orphan":True},"named orphan or undeclared volume"),
    ({"owned":False},"foreign or unknown checkout ownership"),
])
def test_unknown_named_volume_never_removed(tmp_path,monkeypatch,flags,why):
    server,docker,state=make(tmp_path,monkeypatch,**flags)
    before=state.read_bytes()
    with pytest.raises(EnvError,match=why):
        server.reset(SITE)
    assert not docker.mutations and state.read_bytes()==before


def test_fresh_absent_requires_free_bound_port(tmp_path,monkeypatch):
    server,docker,state=make(tmp_path,monkeypatch,exists=False)
    before=state.read_bytes()
    from parity import docker_ownership
    actual=docker_ownership.verify_project
    monkeypatch.setattr(docker_ownership,"verify_project",
        lambda *a,**k:actual(*a,**k,free=lambda port:False))
    with pytest.raises(EnvError,match="unowned process occupies declared loopback port"):
        server.reset(SITE)
    assert not docker.mutations and state.read_bytes()==before


def test_fresh_up_without_volume_provenance_is_refused(tmp_path,monkeypatch):
    server,docker,state=make(tmp_path,monkeypatch,exists=False)
    before=state.read_bytes()
    with pytest.raises(EnvError,match="fresh Compose volumes lack"):
        server.up(SITE)
    assert not docker.mutations and state.read_bytes()==before


def test_cache_outside_checkout_rejected_before_inventory(tmp_path,monkeypatch):
    server,docker,_=make(tmp_path,monkeypatch,exists=False)
    state=tmp_path/"outside.env";state.write_text("not owned here")
    server.env_file=state
    with pytest.raises(EnvError,match="cached state is outside the checkout"):
        server.reset(SITE)
    assert not docker.mutations and state.read_text()=="not owned here"



def test_remote_docker_context_fails_closed(tmp_path,monkeypatch):
    server,docker,state=make(tmp_path,monkeypatch,exists=False)
    monkeypatch.delenv("DOCKER_HOST",raising=False)
    docker.remote=True
    before=state.read_bytes()
    with pytest.raises(EnvError,match="verified local socket"):
        server.reset(SITE)
    assert not docker.mutations and state.read_bytes()==before

def test_local_env_override_does_not_mask_remote_context(tmp_path,monkeypatch):
    server,docker,state=make(tmp_path,monkeypatch,exists=False)
    monkeypatch.setenv("DOCKER_HOST","unix:///var/run/docker.sock")
    docker.remote=True
    before=state.read_bytes()
    with pytest.raises(EnvError,match="verified local socket"):
        server.reset(SITE)
    assert not docker.mutations and state.read_bytes()==before


def test_the_first_question_to_a_new_app_is_asked_again(monkeypatch):
    from parity import dockersites

    monkeypatch.setattr(dockersites.time, "sleep", lambda _: None)
    answers = [(404, None), (429, None), (200, [])]
    site = dockersites.SiteContext("x-1", "http://127.0.0.1:1", "u", "e", "p", print, str, http=lambda *_: answers.pop(0))
    assert site.first_answer("http://127.0.0.1:1/boards", {}) == (200, []) and not answers
    answers[:] = [(401, None)]
    assert site.first_answer("http://127.0.0.1:1/boards", {})[0] == 401
