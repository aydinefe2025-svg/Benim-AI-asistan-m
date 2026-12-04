#pragma once
#include "live_grid_stage.hpp"
namespace j0740 {
// An interior active cell and both face neighbours require centered 4-node
// interpolation: cells lo/hi need [id-1,id+2] in vertex range [0,64].
// This is a support check, not a star/atmosphere radius or density filter.
inline constexpr bool dynamic_stencil_supported(I3 id) {
  for (int i : id) if (i < 2 || i > Snapshot::N-3) return false;
  return true;
}
}
