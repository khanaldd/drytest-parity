"""Fail-closed read-only Docker ownership inventory for legacy test servers."""
from __future__ import annotations

import hashlib
import json
import os
import re
import socket
from pathlib import Path
from urllib.parse import urlsplit

from .errors import EnvError

# Not "parity-<site>": older checkouts made projects with that name, and their volumes are not ours to reset (2026-12-22).
PREFIX = "parity-bugs-"
PROJECT = "com.docker.compose.project"
WORKDIR = PROJECT + ".working_dir"
CONFIG = PROJECT + ".config_files"
VOLUME = "com.docker.compose.volume"
OWNER = "io.parity.checkout.owner"
NETWORK = "com.docker.compose.network"
_CONTAINER = r'{"id":{{json .Id}},"name":{{json .Name}},"labels":{{json .Config.Labels}},"mounts":{{json .Mounts}},"ports":{{json .NetworkSettings.Ports}},"running":{{json .State.Running}}}'
_NET = r'{"name":{{json .Name}},"labels":{{json .Labels}},"attached":{{json .Containers}}}'
_VOLUME = r'{"name":{{json .Name}},"labels":{{json .Labels}}}'


def _path(value):
    return os.path.normcase(str(Path(value).resolve()))


def owner_for(root):
    return hashlib.sha256(_path(root).encode("utf8")).hexdigest()


def _free(port):
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as probe:
        if hasattr(socket,"SO_EXCLUSIVEADDRUSE"):
            probe.setsockopt(socket.SOL_SOCKET,socket.SO_EXCLUSIVEADDRUSE,1)
        else:
            # Linux keeps a port for a minute after its last connection closed, though no program holds it any more: the
            # server a run had just stopped blocked its own next start for 90 s. With this only a listener counts.
            probe.setsockopt(socket.SOL_SOCKET,socket.SO_REUSEADDR,1)
        try:
            probe.bind(("127.0.0.1",port))
            return True
        except OSError:
            return False


def _lines(value):
    return set(value.split())


def _inputs(root,name,service):
    if not re.fullmatch(r"[a-z0-9][a-z0-9-]*",name):
        raise ValueError("invalid site name")
    compose=root/"docker"/name/"compose.yml"
    cfg=root/"config"/name/"service.toml"
    if (not compose.is_file() or not cfg.is_file() or compose.resolve()!=compose.absolute()
            or cfg.resolve()!=cfg.absolute() or not compose.resolve().is_relative_to(root.resolve())
            or not cfg.resolve().is_relative_to(root.resolve())):
        raise ValueError("unverified local configuration or Compose source")
    endpoint=urlsplit(service.server.url)
    if (service.name!=name or endpoint.scheme!="http"
            or endpoint.hostname!="127.0.0.1" or endpoint.username or endpoint.password
            or not endpoint.port or endpoint.path not in ("","/") or endpoint.query or endpoint.fragment):
        raise ValueError("unexpected local service binding")
    return compose,endpoint.port


def verify_project(root,name,service,docker,compose_config,free=_free,*,creating=False):
    """Return normalized intended ownership. Never change Docker, cached credentials or files.

    Compose's common project name is not a checkout identity. Mounting a volume under a
    verified container does not establish who originally owned that volume.
    """
    project=PREFIX+name
    def reject(reason):
        return EnvError(f"Docker ownership check refused for {project}: {reason}. No project or credentials changed")
    try:
        compose, expected_port = _inputs(root,name,service)
        context=docker("context","show").strip()
        if not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9_.-]*",context):
            raise ValueError("Docker context name did not verify")
        endpoint=docker("context","inspect",context,"--format","{{.Endpoints.docker.Host}}").strip()
        override=os.environ.get("DOCKER_HOST")
        # Concurrent DOCKER_CONTEXT and DOCKER_HOST overrides must never turn a remote context into
        # an apparent local endpoint. Reject any nonlocal source rather than guessing CLI precedence.
        endpoints=[endpoint]+([override] if override else [])
        if not all(host.startswith(("npipe:////./pipe/","unix:///")) for host in endpoints):
            raise ValueError("Docker does not use a verified local socket")
        config = compose_config()
        if config.get("name")!=project:
            raise ValueError("different Compose project")
        ports=set()
        for svc in config["services"].values():
            for port in svc.get("ports",[]):
                published=str(port.get("published",""))
                if (port.get("host_ip")!="127.0.0.1" or port.get("protocol","tcp")!="tcp"
                        or not published.isdigit() or not 1<=int(published)<=65535):
                    raise ValueError("unscoped or unsupported Compose port")
                ports.add(int(published))
        if expected_port not in ports:
            raise ValueError("service endpoint does not match Compose port")
        declared={}
        declared_labels={}
        for logical,v in config.get("volumes",{}).items():
            actual=v.get("name",project+"_"+logical)
            if (v.get("external") or actual in declared or not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9_.-]*",actual)):
                raise ValueError("external, duplicate or unsupported Compose volume")
            declared[actual]=logical
            declared_labels[actual]=v.get("labels") or {}

        # Include non-running/orphan containers and name collisions with missing labels.
        selection=_lines(docker("container","ls","-aq","--filter","label="+PROJECT+"="+project))
        selection|=_lines(docker("container","ls","-aq","--filter","name=^/"+project+"[-_]"))
        selection|=_lines(docker("container","ls","-aq","--filter","name=^/"+project+"$"))
        for svc in config["services"].values():
            explicit=svc.get("container_name")
            if explicit:
                if not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9_.-]*",explicit):
                    raise ValueError("invalid explicit container name")
                selection|=_lines(docker("container","ls","-aq","--filter","name=^/"+re.escape(explicit)+"$"))
        expected_workdir=_path(compose.parent)
        expected_config=_path(compose)
        occupied=set()
        mounted=set()
        container_ids=set()
        for ident in sorted(selection):
            if not re.fullmatch(r"[0-9a-fA-F]{12,64}",ident):
                raise ValueError("unrecognized Docker container identifier")
            info=json.loads(docker("container","inspect","--format",_CONTAINER,ident))
            labels=info["labels"] or {}
            container_ids.add(info["id"])
            if (labels.get(PROJECT)!=project or not labels.get(WORKDIR) or not labels.get(CONFIG)
                    or _path(labels[WORKDIR])!=expected_workdir or _path(labels[CONFIG])!=expected_config):
                raise ValueError("existing container has foreign or unknown checkout provenance")
            if not isinstance(info["mounts"],list):
                raise ValueError("container mount inventory missing")
            for mount in info["mounts"]:
                if mount.get("Type")=="volume":
                    mountname=mount.get("Name")
                    if mountname not in declared:
                        raise ValueError("container has undeclared or orphan volume")
                    mounted.add(mountname)
            if info["running"]:
                for proto,bindings in (info["ports"] or {}).items():
                    for binding in bindings or []:
                        val=binding.get("HostPort","")
                        if (binding.get("HostIp")!="127.0.0.1" or not proto.endswith("/tcp")
                                or not str(val).isdigit() or int(val) not in ports):
                            raise ValueError("existing container publishes a foreign or unexpected port")
                        occupied.add(int(val))

        # All named volumes in this project and this project's namespace, not just attached ones.
        names=_lines(docker("volume","ls","-q"))
        volumes=_lines(docker("volume","ls","-q","--filter","label="+PROJECT+"="+project))
        volumes|={v for v in names if v in declared or v==project or v.startswith(project+"_") or v.startswith(project+"-")}
        if not mounted<=volumes:
            raise ValueError("mounted volume missing from inventory")
        for name_ in sorted(volumes):
            if name_ not in declared:
                raise ValueError("named orphan or undeclared volume has no safe reset scope")
            info=json.loads(docker("volume","inspect","--format",_VOLUME,name_))
            labels=info["labels"] or {}
            if (info["name"]!=name_ or labels.get(PROJECT)!=project or labels.get(VOLUME)!=declared[name_]
                    or labels.get(OWNER)!=owner_for(root)):
                raise ValueError("existing volume has foreign or unknown checkout ownership")
            users=_lines(docker("container","ls","-aq","--filter","volume="+name_))
            if not users<=selection:
                raise ValueError("managed volume is attached outside this checkout project")
        if creating and any(declared_labels[n].get(OWNER)!=owner_for(root) for n in set(declared)-volumes):
            raise ValueError("fresh Compose volumes lack a declared checkout ownership label")
        declared_networks={}
        for logical, definition in config.get("networks",{}).items():
            actual=definition.get("name",project+"_"+logical)
            if (definition.get("external") or actual in declared_networks
                    or not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9_.-]*",actual)):
                raise ValueError("external, duplicate or unsupported Compose network")
            declared_networks[actual]=logical
        networks=_lines(docker("network","ls","--format","{{.Name}}","--filter","label="+PROJECT+"="+project))
        all_networks=_lines(docker("network","ls","--format","{{.Name}}"))
        networks|={n for n in all_networks if n in declared_networks or n.startswith(project+"_") or n==project}
        for n in sorted(networks):
            if n not in declared_networks:
                raise ValueError("named orphan or undeclared network has no safe reset scope")
            info=json.loads(docker("network","inspect","--format",_NET,n))
            labels=info["labels"] or {}
            attached=set(info["attached"] or {})
            if (info["name"]!=n or labels.get(PROJECT)!=project or labels.get(NETWORK)!=declared_networks[n]
                    or not attached<=container_ids or (not attached and labels.get(OWNER)!=owner_for(root))):
                raise ValueError("existing network has foreign or unknown checkout ownership")
        for port in ports-occupied:
            if not free(port):
                raise ValueError(f"unowned process occupies declared loopback port {port}")
        return {"project":project,"containers":len(selection),"volumes":len(volumes),"ports":sorted(ports)}
    except (ValueError,TypeError,KeyError,AttributeError) as exc:
        reason = str(exc) if isinstance(exc,ValueError) and not isinstance(exc,json.JSONDecodeError) else "malformed ownership inventory"
        raise reject(reason) from None
    except (EnvError,OSError):
        raise reject("could not establish Docker/Compose ownership") from None

