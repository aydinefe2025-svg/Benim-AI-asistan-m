"""Respect the authoritative thermodynamic variable at atmosphere and C2P closure."""
import hashlib,json,pathlib,sys
root=pathlib.Path(sys.argv[1])
patches=json.loads("[{\"path\":\"Con2PrimFactory/src/atmo.hxx\",\"blob\":\"581a242b32b67f13ec1a05f300c0a26164773cdc\",\"old\":\"  const CCTK_REAL press_atm =\\n      eos_3p->press_from_rho_temp_ye(rho_atm, temp_atm, Ye_atm);\\n  const CCTK_REAL entropy_atm =\\n      eos_3p->kappa_from_rho_temp_ye(rho_atm, temp_atm, Ye_atm);\",\"replacement\":\"  const bool temperature_primary = thermal_eos_atmo && !use_press_atmo;\\n  const CCTK_REAL press_atm = temperature_primary\\n      ? eos_3p->press_from_rho_temp_ye(rho_atm, temp_atm, Ye_atm)\\n      : eos_3p->press_from_rho_eps_ye(rho_atm, eps_atm, Ye_atm);\\n  const CCTK_REAL entropy_atm = temperature_primary\\n      ? eos_3p->kappa_from_rho_temp_ye(rho_atm, temp_atm, Ye_atm)\\n      : eos_3p->kappa_from_rho_eps_ye(rho_atm, eps_atm, Ye_atm);\"},{\"path\":\"Con2PrimFactory/src/c2p.hxx\",\"blob\":\"bffc83d9e29bec8bca0ec81cdf042cf6bb552cd2\",\"old\":\"  pv.press = eos_3p->press_from_rho_temp_ye(pv.rho, pv.temperature, pv.Ye);\\n  pv.entropy = eos_3p->kappa_from_rho_temp_ye(pv.rho, pv.temperature, pv.Ye);\",\"replacement\":\"  if (use_temp) {\\n    pv.press = eos_3p->press_from_rho_temp_ye(pv.rho, pv.temperature, pv.Ye);\\n    pv.entropy = eos_3p->kappa_from_rho_temp_ye(pv.rho, pv.temperature, pv.Ye);\\n  } else {\\n    pv.press = eos_3p->press_from_rho_eps_ye(pv.rho, pv.eps, pv.Ye);\\n    pv.entropy = eos_3p->kappa_from_rho_eps_ye(pv.rho, pv.eps, pv.Ye);\\n  }\"}]")
prepared=[]
for p in patches:
    f=root/p['path']; b=f.read_bytes()
    assert hashlib.sha1(b'blob '+str(len(b)).encode()+b'\0'+b).hexdigest()==p['blob'],f
    s=b.decode()
    assert s.count(p['old'])==1,f
    prepared.append((f,s.replace(p['old'],p['replacement'],1)))
for f,s in prepared:
    f.write_text(s)
    print('ENERGY_CLOSURE_PATCH',f,hashlib.sha256(f.read_bytes()).hexdigest(),flush=True)
