"""Install opt-in shared-node ownership before the existing Z4c halo sync."""
from pathlib import Path
import subprocess
import sys


PIN = "3e8e83f47f1476375c5fdf897e9a644f1a81fc3b"


def once(src, old, new):
    if src.count(old) != 1:
        raise ValueError(f"unexpected CarpetX patch anchor: {old[:95]}")
    return src.replace(old, new, 1)


def install(repo):
    head = subprocess.check_output(["git", "-C", str(repo), "rev-parse", "HEAD"], text=True).strip()
    if head != PIN:
        raise ValueError(f"unexpected CarpetX revision: {head}")
    comm = repo / "CarpetX/src/comm"
    target = comm / "sync.cxx"
    helper = comm / "z4c_node_owner_sync.hxx"
    if helper.exists():
        raise ValueError("refusing to replace an existing node sync header")
    src = target.read_text()
    src = once(src, '#include "comm/fillpatch_inside.hxx"\n',
               '#include "comm/fillpatch_inside.hxx"\n#include "comm/z4c_node_owner_sync.hxx"\n')
    src = once(src, '#include <cassert>\n', '#include <cassert>\n#include <cstdlib>\n#include <cstring>\n')
    idx = src.index("static void SyncGroupsSubcycling(")
    lockstep, rest = src[:idx], src[idx:]
    lockstep = once(lockstep, "  write_scopes_t scopes;\n", """  const auto opt_in = [](const char *name) {
    const char *value = std::getenv(name);
    return value && std::strcmp(value, "1") == 0;
  };
  const bool j0740_enabled =
      max_num_levels == 1 && !do_reflux &&
      opt_in("J0740_ENABLE_DYNAMIC_CANDIDATE") &&
      opt_in("J0740_SYNC_Z4C_SHARED_NODES");
  const auto j0740_z4c_group = [&](const gi_t gi) {
    if (!j0740_enabled)
      return false;
    for (const char *name : {"Z4c::chi", "Z4c::gamma_tilde", "Z4c::K_hat",
                             "Z4c::A_tilde", "Z4c::Gam_tilde", "Z4c::Theta",
                             "Z4c::alphaG", "Z4c::betaG"})
      if (gi.index() == CCTK_GroupIndex(name))
        return true;
    return false;
  };

  write_scopes_t scopes;
""")
    lockstep = once(lockstep, ".fills = make_valid_ghosts(),",
                   ".fills = make_valid_ghosts() |\n                                    (j0740_z4c_group(gi) ? make_valid_int() : valid_t{}),")
    old = """              [&tasks2, &leveldata, &scopes, gi, tl, &ext]() {
                FillPatch_Sync(tasks2, scopes.mfab(leveldata.level, gi, tl),
                               ext.patch(leveldata.level.patch())
                                   .amrcore()
                                   .Geom(leveldata.level.index()));
              });"""
    new = """              [&tasks2, &leveldata, &scopes, gi, tl, &ext,
               owner_sync = j0740_z4c_group(gi)]() {
                auto &state = scopes.mfab(leveldata.level, gi, tl);
                const auto &geom = ext.patch(leveldata.level.patch())
                                       .amrcore()
                                       .Geom(leveldata.level.index());
                if (j0740_owner_sync(state, geom, owner_sync))
                  CCTK_VINFO("J0740_Z4C_SHARED_NODE_OWNER_SYNC group=%s tl=%d",
                             ext.record(gi).groupname.c_str(), tl.index());
                FillPatch_Sync(tasks2, state, geom);
              });"""
    lockstep = once(lockstep, old, new)
    text = (Path(__file__).parent / "native_stage/dynamic_volume/z4c_node_owner_sync.hxx").read_text()
    helper.write_text(text)
    target.write_text(lockstep + rest)


if __name__ == "__main__":
    install(Path(sys.argv[1]))
    print("J0740_Z4C_OWNER_SYNC_INSTALLED_DEFAULT_OFF")
