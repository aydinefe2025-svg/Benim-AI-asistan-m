"""Pinned CPU t=0-only Tmunu sign-repair diagnostic; NOT a constraint solution."""
import hashlib,pathlib,sys
root=pathlib.Path(sys.argv[1])/'AsterX/src'
here=pathlib.Path(__file__).resolve().parent
path=root/'tmunu.cxx';data=path.read_bytes()
assert hashlib.sha1(f'blob {len(data)}\0'.encode()+data).hexdigest()=='916f0dea1686f7763bcb2ef2ca72bd127188492f'
s=data.decode()
def replace(old,new):
 global s
 assert s.count(old)==1,(old,s.count(old))
 s=s.replace(old,new)
replace('#include "aster_utils.hxx"','#include "aster_utils.hxx"\n#include "j0740_tmunu_admissibility.hxx"\n#include <cstdlib>')
replace('  const bool use_v_vec = CCTK_EQUALS(recon_type, "v_vec");','''  const bool use_v_vec = CCTK_EQUALS(recon_type, "v_vec");
  const bool j0740_sign_gate = std::getenv("J0740_TMUNU_SIGN_GATE") != nullptr;
  if (j0740_sign_gate && (use_v_vec || cctk_iteration != 0 ||
                         CCTK_nProcs(cctkGH) != 1))
    CCTK_ERROR("J0740 Tmunu sign diagnostic requires z_vec, iteration zero, one rank");''')
replace('''        const CCTK_REAL rho_avg = calc_avg_c2v<interp_order>(rho, p);
        const CCTK_REAL eps_avg = calc_avg_c2v<interp_order>(eps, p);
        const CCTK_REAL press_avg = calc_avg_c2v<interp_order>(press, p);''','''        CCTK_REAL rho_avg = calc_avg_c2v<interp_order>(rho, p);
        CCTK_REAL eps_avg = calc_avg_c2v<interp_order>(eps, p);
        CCTK_REAL press_avg = calc_avg_c2v<interp_order>(press, p);
        const bool j0740_fallback = j0740_sign_gate && interp_order == 4 &&
          j0740_tmunu_guard::use_second(rho_avg, eps_avg, press_avg);
        if (j0740_fallback) {
          rho_avg = calc_avg_c2v<2>(rho, p);
          eps_avg = calc_avg_c2v<2>(eps, p);
          press_avg = calc_avg_c2v<2>(press, p);
        }
        if (j0740_sign_gate && !j0740_tmunu_guard::valid(rho_avg, eps_avg, press_avg))
          CCTK_ERROR("J0740 Tmunu invalid primitive interpolation");''')
for expr in ('gf_Bvecs(i)','gf_vels(0)','gf_vels(1)','gf_vels(2)','gf_zvecs(i)'):
 old=f'calc_avg_c2v<interp_order>({expr}, p)'
 replace(old,f'(j0740_fallback ? calc_avg_c2v<2>({expr}, p) : {old})')
replace('''        /* Computing [ \\rho(1+\\epsilon) + Pgas ]*W^2 = \\rho * h * W^2 */''','''        if (j0740_sign_gate) {
          for (int d = 0; d < 3; ++d)
            if (Bup_avg(d) != 0 || !j0740_tmunu_guard::finite64(vup_avg(d)))
              CCTK_ERROR("J0740 Tmunu requires finite nonmagnetic states");
          if (!j0740_tmunu_guard::finite64(w_lor) || w_lor < 1.)
            CCTK_ERROR("J0740 Tmunu invalid Lorentz factor");
        }

        /* Computing [ \\rho(1+\\epsilon) + Pgas ]*W^2 = \\rho * h * W^2 */''')
header=(here/'j0740_tmunu_admissibility.hxx').read_bytes()
assert hashlib.sha256(header).hexdigest()=='3f0987c145c2ec460b3915581ade12c0d1f68f50e39a5631c13d1e906053e7c3'
assert not (root/'j0740_tmunu_admissibility.hxx').exists()
(root/'j0740_tmunu_admissibility.hxx').write_bytes(header)
path.write_text(s)
print('J0740_TMUNU_SIGN_DIAGNOSTIC_INSTALLED',hashlib.sha256(path.read_bytes()).hexdigest())
