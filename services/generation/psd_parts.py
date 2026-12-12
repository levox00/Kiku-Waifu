"""Describe native PSD Parts folders while retaining the original back-to-front stacking order."""
from itertools import groupby


def pixel_layers(group, path=()):
    for layer in group:
        if layer.is_group():
            yield from pixel_layers(layer,(*path,layer.name))
        else:
            yield path,layer


def part_folders(ordered, source, bindings):
    """Make contiguous folder runs. A concealed patch belongs to its moving receiver."""
    imported = source["authoringImport"]
    fragments = imported.get("fragmentParents",{})
    names = {row["id"]:row["name"] for row in imported["layers"]}
    coarse_names = {row["id"]:row["name"] for row in source.get("layers",[])}
    followers = {item["id"]:item["movesWith"] for item in bindings}
    receivers = set(followers.values())
    paths = {}
    for ident,meta in fragments.items():
        parent = meta["sourceLayerId"]
        family = ("hair-"+parent,"Haare - "+coarse_names.get(parent,names.get(parent,parent)))
        path = (family,)
        if meta.get("selection")=="visible-paint-field":
            path += (("part-"+ident,"Teil - "+names[ident]),)
        paths[ident] = path
    for side,eye in imported.get("eyeGroups",{}).items():
        for role,ident in eye["parts"].items():
            component = "Lider" if role in ("upperLid","lowerLid") else "Augapfel"
            title = f"Auge {side.upper()} - {component}"
            paths[ident] = (("eye-"+side+"-"+component,title),)
    for ident in imported.get("mouthGroup",{}).get("parts",{}).values():
        paths[ident] = (("mouth","Mundteile"),)
    if nose := imported.get("noseGroup"):
        for key in ("surround", "backing", "mark"):
            paths[nose[key]] = (("nose", "Nase und Wange"),)
    for ident in receivers:
        paths.setdefault(ident,(("part-"+ident,"Teil - "+names[ident]),))
    for ident,owner in followers.items():
        paths[ident] = paths[owner]

    # Grouping distant siblings together would silently move layers across
    # intervening features. Split those selections into distinct native folders.
    assigned = {}
    used = {name.casefold() for _,name,_,_ in ordered}
    def assign_runs(ids, depth, ancestors):
        def segment(ident):
            route = paths.get(ident,())
            return route[depth] if depth<len(route) else None
        for descriptor,members in groupby(ids,segment):
            if descriptor is None:
                for ident in members:
                    assigned[ident] = ancestors
                continue
            _,base = descriptor
            label = base
            suffix = 1
            while label.casefold() in used:
                suffix += 1
                label = f"{base} ({suffix})"
            used.add(label.casefold())
            assign_runs(list(members),depth+1,(*ancestors,label))
    assign_runs([row[0] for row in ordered],0,())
    return assigned
