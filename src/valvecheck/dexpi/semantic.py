"""Construct, validate, and project the ValveCheck DEXPI 2.0.1 semantic profile."""
from __future__ import annotations

import inspect

from pydexpi import pydexpi_classes as d
from pydexpi.loaders.json_serializer import JsonSerializer
from pydexpi.validation.default_validator import validate

from valvecheck.generator.motifs import DEXPI_TYPES, EQUIPMENT
from valvecheck.generator.tagger import TagAllocator
from valvecheck.schemas import STATEFUL_VALVE_TYPES as STATEFUL_VALVES

SEMANTIC_MAPPING_VERSION = "4.0.0"

CLASSES = {**DEXPI_TYPES, "junction": d.PipeTee, "vent": d.FlowOutPipeOffPageConnector}
KINDS = {cls: kind for kind, cls in CLASSES.items()}
INSTRUMENTS = {
    "FT": "flow",
    "LT": "level",
    "TT": "temperature",
    "PT": "pressure",
    "FIC": "controller",
    "TIC": "controller",
    "PIC": "controller",
}
STATE_NOTE = "ValveCheck displayed valve state"
BOUNDARY_NOTE = "ValveCheck boundary role"


def english(value: str):
    return d.MultiLanguageString(
        singleLanguageStrings=[d.SingleLanguageString(language="en", value=value)]
    )


def make_item(plant, tag, kind, state, boundary=None):
    prefix, number = tag.rsplit("-", 1)
    if prefix in INSTRUMENTS:
        item = d.ProcessInstrumentationFunction(
            id=tag,
            processInstrumentationFunctionCategory=prefix,
            processInstrumentationFunctionNumber=number,
        )
        plant.processInstrumentationFunctions.append(item)
    elif kind in EQUIPMENT:
        item = CLASSES[kind](id=tag, tagName=tag)
        plant.taggedPlantItems.append(item)
    else:
        fields = {"relief": "positionNumber", "vent": "pipeConnectorNumber"}
        field = fields.get(kind, "pipingComponentNumber")
        item = CLASSES[kind](
            id=tag,
            **({field: tag} if field in CLASSES[kind].model_fields else {}),
        )
        if kind == "vent":
            item.pipeConnectorDescription = english("Vent to atmosphere")
    if state:
        note = d.Note(id=tag + "-state", localNoteIdentifier=STATE_NOTE, noteText=english(state))
        plant.notes.append(note)
        item.referencedNotes.append(note)
    if boundary:
        bnote = d.Note(
            id=tag + "-boundary", localNoteIdentifier=BOUNDARY_NOTE, noteText=english(boundary)
        )
        plant.notes.append(bnote)
        item.referencedNotes.append(bnote)
    return item


def port(item, side):
    node = d.PipingNode(id=f"{item.id}-port-{side}")
    if isinstance(item, d.NozzleOwner):
        nozzle = d.Nozzle(id=f"{item.id}-nozzle-{side}", subTagName=side, nodes=[node])
        item.nozzles.append(nozzle)
        return nozzle, node
    item.nodes.append(node)
    return item, node


def signal(plant, source, target, key):
    if isinstance(source, d.NozzleOwner):
        tap = d.InstrumentNozzle(id=key + "-tap", subTagName="instrument")
        source.nozzles.append(tap)
        sensor = d.ProcessSignalGeneratingFunction(id=key, sensingLocation=tap)
        target.processSignalGeneratingFunctions.append(sensor)
    elif isinstance(target, d.OperatedValve):
        ref = d.OperatedValveReference(id=key + "-ref", valve=target)
        system = d.ActuatingSystem(id=key + "-system", operatedValveReference=ref)
        plant.actuatingSystems.append(system)
        actuator = d.ActuatingFunction(id=key + "-actuator", systems=system)
        source.actuatingFunctions.append(actuator)
        source.signalConveyingFunctions.append(
            d.SignalLineFunction(id=key, source=source, target=actuator)
        )
    else:
        source.signalConveyingFunctions.append(
            d.SignalLineFunction(id=key, source=source, target=target)
        )


def construct(spec, tier: str, seed: int):
    tier_norm = tier.lower()
    allocator = TagAllocator(
        seed=seed,
        tier=tier_norm,
        extra_prefixes=(n.tag_prefix for n in spec.nodes if n.tag_prefix),
    )
    run = d.PipingNetworkSystem(id="process-network")
    plant = d.PlantModel(id="plant", pipingNetworkSystems=[run])
    positions, routes = {}, {}
    owned_items = set()
    local_items = {}

    for nspec in spec.nodes:
        tag = allocator.allocate(nspec.type, tag_prefix=nspec.tag_prefix)
        item = make_item(plant, tag, nspec.type, nspec.state, nspec.boundary)
        positions[tag] = dict(
            motif_id=nspec.motif_id,
            col=nspec.col,
            lane=nspec.lane,
            role=nspec.role,
        )
        local_items[nspec.local_id] = item

    # Group instruments by their owning or parent motif into InstrumentationLoopFunctions
    for inst in spec.motifs:
        instruments = [
            local_items[nid]
            for nid in inst.node_ids
            if isinstance(local_items[nid], d.ProcessInstrumentationFunction)
        ]
        if instruments:
            plant.instrumentationLoopFunctions.append(
                d.InstrumentationLoopFunction(
                    id=f"loop-{inst.id}",
                    instrumentationLoopFunctionNumber=str(inst.id + 1),
                    processInstrumentationFunctions=instruments,
                )
            )

    for link in spec.links:
        a = local_items[link.src]
        b = local_items[link.dst]
        key = f"L{len(routes) + 1:03}"
        routes[key] = dict(
            start=link.start,
            end=link.end,
            signal=link.signal,
            role=link.role,
        )
        if link.signal:
            signal(plant, a, b, key)
            continue
        src, src_node = port(a, link.start)
        dst, dst_node = port(b, link.end)
        pipe = d.Pipe(
            id=key,
            sourceItem=src,
            sourceNode=src_node,
            targetItem=dst,
            targetNode=dst_node,
        )
        seg = d.PipingNetworkSegment(
            id=key + "-segment",
            connections=[pipe],
            sourceItem=src,
            sourceNode=src_node,
            targetItem=dst,
        )
        if isinstance(dst, d.PipingNetworkSegmentItem) and dst.id not in owned_items:
            seg.items.append(dst)
            owned_items.add(dst.id)
        else:
            seg.targetNode = dst_node
        run.segments.append(seg)

    instances = []
    children_map = {}
    for inst in spec.motifs:
        if inst.parent_id is not None:
            children_map.setdefault(inst.parent_id, []).append(inst.id)
    for inst in spec.motifs:
        instances.append(
            dict(
                id=inst.id,
                name=inst.name,
                version=inst.version,
                role=inst.role,
                parent_id=inst.parent_id,
                child_motifs=children_map.get(inst.id, []),
                params=inst.params,
                declared_inlets=[local_items[nid].id for nid in inst.inlets],
                declared_outlets=[local_items[nid].id for nid in inst.outlets],
                inlets=[],
                outlets=[],
                terminal_sources=[],
                terminal_sinks=[],
                owned_nodes=[local_items[nid].id for nid in inst.node_ids],
                nodes=[local_items[nid].id for nid in inst.node_ids],
            )
        )

    composition_meta = dict(
        family=spec.family,
        branch_nesting_depth=spec.branch_nesting_depth,
        requested_knobs=spec.requested_knobs,
        variants=spec.variants,
    )

    model = d.EngineeringModel(
        id=f"pid_{tier_norm}_{seed}",
        conceptualModel=plant,
        originatingSystemName="ValveCheck Graph-First Generator v4",
    )
    return model, positions, routes, instances, composition_meta


def require_valid(model):
    issues = validate(model)
    if issues:
        raise ValueError(
            "pyDEXPI validation failed:\n"
            + "\n".join(f"{i.applied_rule_id}: {i.long_description}" for i in issues)
        )
    return len(issues)


def validated_snapshot(model):
    construction_issues = require_valid(model)
    codec = JsonSerializer(indent=2)
    data = codec.export_to_bytes(model)
    restored = codec.load_from_bytes(data)
    if restored is None or codec.get_loading_errors():
        raise ValueError(f"pyDEXPI reload failed: {codec.get_loading_errors()}")
    reload_issues = require_valid(restored)
    validation_report = dict(
        validator=f"{validate.__module__}.{validate.__name__}",
        validator_signature=str(inspect.signature(validate)),
        scope="EngineeringModel",
        construction_issues=construction_issues,
        reload_issues=reload_issues,
        serialized_model_revalidated=True,
    )
    return restored, data, validation_report


def project(model):
    """No motif, layout or drawing input: topology comes from model references."""
    plant = model.conceptualModel
    nodes, edges = {}, []
    nozzles = {
        nozzle.id: item.id
        for item in plant.taggedPlantItems
        for nozzle in item.nozzles
    }
    items = list(plant.taggedPlantItems) + list(plant.processInstrumentationFunctions)
    for system in plant.pipingNetworkSystems:
        for seg in system.segments:
            items.extend(seg.items)
            for pipe in seg.connections:
                a, b = pipe.sourceItem.id, pipe.targetItem.id
                edges.append(
                    dict(
                        id=pipe.id,
                        type="PROCESS_PIPE",
                        source=nozzles.get(a, a),
                        target=nozzles.get(b, b),
                        source_node=pipe.sourceNode.id,
                        target_node=pipe.targetNode.id,
                    )
                )
    seen_tags = set()
    for item in items:
        if isinstance(item, d.ProcessInstrumentationFunction):
            category = item.processInstrumentationFunctionCategory
            if category not in INSTRUMENTS:
                raise ValueError(f"Unsupported instrument category '{category}' on {item.id}")
            kind = INSTRUMENTS[category]
            tag = f"{category}-{item.processInstrumentationFunctionNumber}"
        else:
            if type(item) not in KINDS:
                raise ValueError(f"Unsupported DEXPI class {type(item).__name__} on {item.id}")
            kind = KINDS[type(item)]
            tag = (
                getattr(item, "tagName", None)
                or getattr(item, "pipingComponentNumber", None)
                or getattr(item, "positionNumber", None)
                or getattr(item, "pipeConnectorNumber", None)
                or item.id
            )
        if item.id in nodes:
            raise ValueError(f"Duplicate semantic node ID: {item.id}")
        if tag in seen_tags:
            raise ValueError(f"Duplicate semantic tag: {tag}")
        seen_tags.add(tag)
        n = dict(id=item.id, tag=tag, type=kind, dexpi_type=type(item).__name__)
        state_vals = []
        boundary_vals = []
        for note in item.referencedNotes:
            if not note.noteText or not note.noteText.singleLanguageStrings:
                raise ValueError(f"Malformed note {note.id} on {item.id}")
            val = note.noteText.singleLanguageStrings[0].value
            if note.localNoteIdentifier == STATE_NOTE:
                if val not in ("open", "closed"):
                    raise ValueError(f"Invalid state '{val}' on {item.id}")
                state_vals.append(val)
            elif note.localNoteIdentifier == BOUNDARY_NOTE:
                if val not in ("source", "sink"):
                    raise ValueError(f"Invalid boundary role '{val}' on {item.id}")
                boundary_vals.append(val)
        if len(state_vals) > 1:
            raise ValueError(f"Conflicting valve state notes on {item.id}: {state_vals}")
        if kind in STATEFUL_VALVES and not state_vals:
            raise ValueError(f"Missing valve state note on {item.id} ({kind})")
        if state_vals:
            n["state"] = state_vals[0]
        if len(boundary_vals) > 1:
            raise ValueError(f"Conflicting boundary notes on {item.id}: {boundary_vals}")
        if boundary_vals:
            n["boundary"] = boundary_vals[0]
        nodes[item.id] = n
    for pif in plant.processInstrumentationFunctions:
        for sensing in pif.processSignalGeneratingFunctions:
            edges.append(
                dict(
                    id=sensing.id,
                    type="SIGNAL_LINE",
                    source=nozzles[sensing.sensingLocation.id],
                    target=pif.id,
                )
            )
        for link in pif.signalConveyingFunctions:
            target = link.target
            if isinstance(target, d.ActuatingFunction):
                target = target.systems.operatedValveReference.valve
            edges.append(
                dict(
                    id=link.id,
                    type="SIGNAL_LINE",
                    source=link.source.id,
                    target=target.id,
                )
            )
    return nodes, sorted(edges, key=lambda edge: edge["id"])


def bind_and_validate_motif_interfaces(instances, nodes, edges, routes):
    """Derive and verify motif interface bindings against the reloaded pyDEXPI graph."""
    process_edges = [e for e in edges if e["type"] == "PROCESS_PIPE"]
    by_id = {inst["id"]: inst for inst in instances}

    # Check owned_nodes do not overlap across motifs (no double-counting)
    seen_owned = {}
    for inst in instances:
        for nid in inst["owned_nodes"]:
            if nid not in nodes:
                raise ValueError(f"Motif {inst['id']} ({inst['name']}) references unknown node {nid}")
            if nid in seen_owned:
                raise ValueError(f"Node {nid} double-counted in motifs {seen_owned[nid]} and {inst['id']}")
            seen_owned[nid] = inst["id"]

    # Compute subtree node ownership (for parent motifs that contain child motifs)
    def _subtree_nodes(mid):
        s = set(by_id[mid]["owned_nodes"])
        for cid in by_id[mid].get("child_motifs", []):
            s |= _subtree_nodes(cid)
        return s

    bound_instances = []
    for inst in instances:
        own_set = set(inst["owned_nodes"])
        sub_set = _subtree_nodes(inst["id"])
        # External process edges crossing the motif's boundary (using subtree for parent containers like parallel_pumps)
        scope_set = sub_set if inst["name"] in ("parallel_pumps", "vessel_transfer") else own_set

        actual_inlets = []
        actual_outlets = []
        for e in process_edges:
            r = routes[e["id"]]
            src_in = e["source"] in scope_set
            dst_in = e["target"] in scope_set
            if not src_in and dst_in:
                actual_inlets.append(
                    dict(
                        node_id=e["target"],
                        port=r["end"],
                        edge_id=e["id"],
                        source_node=e["source"],
                        source_port=r["start"],
                    )
                )
            elif src_in and not dst_in:
                actual_outlets.append(
                    dict(
                        node_id=e["source"],
                        port=r["start"],
                        edge_id=e["id"],
                        target_node=e["target"],
                        target_port=r["end"],
                    )
                )

        dec_in = sorted(inst["declared_inlets"])
        act_in = sorted(b["node_id"] for b in actual_inlets)
        if dec_in != act_in:
            raise ValueError(
                f"Motif {inst['id']} ({inst['name']}, role={inst['role']}) inlet mismatch: "
                f"declared={dec_in} vs projected={act_in}"
            )
        dec_out = sorted(inst["declared_outlets"])
        act_out = sorted(b["node_id"] for b in actual_outlets)
        if dec_out != act_out:
            raise ValueError(
                f"Motif {inst['id']} ({inst['name']}, role={inst['role']}) outlet mismatch: "
                f"declared={dec_out} vs projected={act_out}"
            )

        term_sources = sorted(nid for nid in scope_set if nodes[nid].get("boundary") == "source")
        term_sinks = sorted(nid for nid in scope_set if nodes[nid].get("boundary") == "sink")

        updated = dict(inst)
        updated["inlets"] = sorted(actual_inlets, key=lambda b: (b["edge_id"], b["port"]))
        updated["outlets"] = sorted(actual_outlets, key=lambda b: (b["edge_id"], b["port"]))
        updated["terminal_sources"] = term_sources
        updated["terminal_sinks"] = term_sinks
        bound_instances.append(updated)

    return bound_instances
