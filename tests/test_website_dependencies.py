from types import SimpleNamespace as NS
import pytest

from parity.journeys.dependencies import Prerequisites


def fact(id, operation, record="", value="", remedy="", ids=()):
    return dict(id=id, operation=operation, record=record, value=value,
                remedy=remedy, evidence_ids=ids, strength="demonstrated")


def item(name="", value="", role="textbox", focused=False, enabled=True):
    return NS(name=name, value=value, role=role, focused=focused, enabled=enabled, invalid=False,
              actions=("click",) if role in ("option", "listitem") else ("type",))


@pytest.mark.parametrize("name,label,downstream",[("Quartz Item","Name","purchase"),("Trip Agenda","Title","edit")])
def test_same_record_dependency_blocks_guidance_and_actions_until_live_confirmation(name,label,downstream):
    created=fact("draft:W1","create",name,name,label,("W1","W2"))
    use=fact("submission:W5",downstream,name,ids=("W3","W5"))
    route=fact("route:2:"+downstream,downstream)
    graph=Prerequisites([created,use,route])
    state=NS(memory_created=set(),query=name,selected="",pending="",object=name)
    typed=NS(elements=[item("Target",name,focused=True)])
    assert graph.blocks(state,typed,use)
    assert graph.blocks(state,typed,route)
    assert not graph.blocks(state,typed,created)
    assert not graph.blocks(state,typed,fact("submission:W6",downstream,"Another Item"))
    assert graph.blocks(state,NS(elements=[item(name,role="option"),item(name,role="option")]),use)
    assert not graph.blocks(state,NS(elements=[item(name,role="option")]),use)
    graph.record_creation(state,NS(elements=[item(label,name)]))
    assert not graph.blocks(state,typed,use)


def test_no_dependency_inferred_from_lookalike_or_unrelated_order():
    created=fact("draft:W7","create","Sample","Sample","Name",("W7","W9"))
    earlier=fact("submission:W4","purchase","Sample",ids=("W3","W4"))
    other=fact("submission:W12","purchase","Different",ids=("W10","W12"))
    graph=Prerequisites([created,earlier,other])
    state=NS(memory_created=set())
    obs=NS(elements=[])
    assert not graph.blocks(state,obs,earlier)
    assert not graph.blocks(state,obs,other)
