#pragma once
#include <array>
#include <atomic>
#include <bit>
#include <cmath>
#include <cstdint>
#include <stdexcept>

namespace j0740ko {
inline constexpr int n=65;
inline constexpr std::uint64_t unseen=0x7ff8000000000007ull;
inline bool finite(std::uint64_t b) { return (b & 0x7ff0000000000000ull)!=0x7ff0000000000000ull; }
inline int index(double x, double y, double z) {
  auto vertex=[](double t){
    if (!finite(std::bit_cast<std::uint64_t>(t)) || t< -24. || t>24.)
      throw std::runtime_error("J0740 KO coordinate outside pinned domain");
    const double q=(t+24.)/.75;
    const long v=std::lround(q);
    if (std::abs(q-v)>1e-10) throw std::runtime_error("J0740 KO non-lattice coordinate");
    return int(v);
  };
  const int i=vertex(x),j=vertex(y),k=vertex(z);
  return (k*n+j)*n+i;
}
struct Reference {
  std::array<std::atomic<std::uint64_t>,n*n*n> baseline;
  Reference() { for (auto &value:baseline) value.store(unseen,std::memory_order_relaxed); }
  double perturbation(int i,double native,bool initial) {
    if(i<0 || i>=n*n*n) throw std::runtime_error("J0740 KO bad vertex index");
    const auto raw=std::bit_cast<std::uint64_t>(native);
    if(!finite(raw)) throw std::runtime_error("J0740 KO nonfinite native correction");
    auto &p=baseline[i];
    if(initial) {
      std::uint64_t absent=unseen;
      if (!p.compare_exchange_strong(absent,raw,std::memory_order_relaxed) && absent!=raw)
        throw std::runtime_error("J0740 KO differing initial tile stencil");
      return 0.;
    }
    const auto fixed=p.load(std::memory_order_relaxed);
    if (!finite(fixed)) throw std::runtime_error("J0740 KO initial stencil missing at later stage");
    // The subtraction must precede application of the coefficient and other RHS terms.
    volatile double delta=native-std::bit_cast<double>(fixed);
    return delta;
  }
};
}
