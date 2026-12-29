#pragma once

#include <AMReX_Geometry.H>
#include <AMReX_MultiFab.H>
#include <AMReX_ParallelDescriptor.H>

namespace CarpetX {

// FillBoundary exchanges halo cells; it leaves intersecting valid nodes alone.
// AMReX provides one topology-defined owner for those nodes. Do this before
// halo fill so both the valid and halo copies derive from the same stage data.
inline bool j0740_owner_sync(amrex::MultiFab &state,
                              const amrex::Geometry &geom, const bool enabled) {
  if (!enabled || !state.ixType().nodeCentered() ||
      state.boxArray().size() <= 1 || geom.isAnyPeriodic() ||
      amrex::ParallelDescriptor::NProcs() != 1)
    return false;
  state.OverrideSync(0, state.nComp(), geom.periodicity());
  return true;
}

} // namespace CarpetX
