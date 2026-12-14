import pathlib,zipfile,json,hashlib,sys,cv2,numpy as np,math,collections
from PIL import Image,ImageDraw,ImageOps
root=pathlib.Path(sys.argv[1]);out=pathlib.Path(sys.argv[2]);out.mkdir(parents=True,exist_ok=True)
cv2.setNumThreads(1);cv2.setRNGSeed(20261215)
inv=json.loads((root/'inventory.json').read_text());ref=cv2.imread(sys.argv[3],0);assert ref is not None
regions={'figure1A':(.178,.087,.860,.416),'lower_panel':(.178,.263,.860,.416),'lower_left':(.178,.263,.536,.416),'figure1B':(.178,.437,.489,.714)}
sift=cv2.SIFT_create(nfeatures=2500);clahe=cv2.createCLAHE(clipLimit=2,tileGridSize=(8,8));bf=cv2.BFMatcher(cv2.NORM_L2)
def resize(im,maxw=1200):
 return cv2.resize(im,None,fx=maxw/im.shape[1],fy=maxw/im.shape[1],interpolation=cv2.INTER_AREA) if im.shape[1]>maxw else im
def features(im):return sift.detectAndCompute(clahe.apply(im),None)
def match(f1,f2):
 k1,d1=f1;k2,d2=f2
 good=[m for m,n in bf.knnMatch(d1,d2,k=2) if m.distance<.75*n.distance] if d1 is not None and d2 is not None and len(d2)>=2 else []
 H,mask=None,None
 if len(good)>=4:
  H,mask=cv2.findHomography(np.float32([k1[m.queryIdx].pt for m in good]),np.float32([k2[m.trainIdx].pt for m in good]),cv2.RANSAC,3,maxIters=5000,confidence=.999)
 n=int(mask.sum()) if mask is not None else 0
 return {'ratio_matches':len(good),'ransac_inliers':n,'inlier_fraction':n/len(good) if good else 0,'screening_candidate':n>=20 and n/len(good)>=.4 if good else False}
h,w=ref.shape;targets={n:features(resize(ref[round(b*h):round(d*h),round(a*w):round(c*w)])) for n,(a,b,c,d) in regions.items()}
by_hash={};depths=[];files=0;dims=collections.Counter();verified_folders=[]
for r in inv['folders']:
 for kind in ('camera','depth'):
  v=r.get(kind,{})
  if not v.get('saved'):continue
  f=root/v['file'];b=f.read_bytes();assert len(b)==v['bytes'] and hashlib.sha256(b).hexdigest()==v['sha256'];files+=1
  with Image.open(f) as im:im.load();dims[(kind,im.size,im.mode)]+=1
  if kind=='camera':by_hash.setdefault(v['sha256'],[]).append((r['folder'],f))
  else:depths.append(r['folder'])
 if all(r.get(k,{}).get('saved') for k in ('camera','depth')):verified_folders.append(r['folder'])
result=[];thumbs=[]
for index,(sha,items) in enumerate(by_hash.items()):
 if len(sys.argv)>4 and not int(sys.argv[4])<=index<int(sys.argv[5]):continue
 f=items[0][1];im=resize(cv2.imread(str(f),0));assert im is not None
 fs=features(im);M=cv2.getRotationMatrix2D((im.shape[1]/2,im.shape[0]/2),2,.8);pos=features(cv2.warpAffine(im,M,(im.shape[1],im.shape[0])));control=match(fs,pos);assert control['ransac_inliers']>=100 and control['inlier_fraction']>.7
 hits={name:match(fs,x) for name,x in targets.items()};result.append({'sha256':sha,'folders':[i for i,_ in items],'control':control,'regions':hits})
 with Image.open(f) as pic:th=ImageOps.contain(pic.convert('RGB'),(280,205));thumbs.append((th,','.join(str(i) for i,_ in items)))
# Exact uniform random 10-test split risk, conditional on full byte inventory.
prob=None
if sum(map(len,by_hash.values()))==30:
 dp=[1]+[0]*30
 for items in by_hash.values():
  k=len(items)
  for j in range(30,k-1,-1):dp[j]+=dp[j-k]
 prob={'total_splits':math.comb(30,10),'group_disjoint_splits':dp[10],'mixed_probability':1-dp[10]/math.comb(30,10)}
report={'verified_images':files,'complete_folders':verified_folders,'camera_count':sum(map(len,by_hash.values())),'unique_camera_hash_count':len(by_hash),'depth_count':len(depths),'dimension_mode_counts':[{ 'kind':k[0],'dimensions':k[1],'mode':k[2],'n':v} for k,v in sorted(dims.items())],'split_risk':prob,'screening_candidates':[{ 'folders':r['folders'],'regions':[k for k,v in r['regions'].items() if v['screening_candidate']]} for r in result if any(v['screening_candidate'] for v in r['regions'].values())],'camera_matches':result,'scope':'1200 px width / 2500 feature diagnostic screening of published PDF figure, not a definitive identity exclusion or metric calibration; actual training/test membership unknown. Threshold 20 inliers and 0.4 fraction is an explicit heuristic, not a validated false-positive bound.'}
(out/'results.json').write_text(json.dumps(report,indent=2,sort_keys=True)+'\n')
if thumbs:
 cols=4;rows=math.ceil(len(thumbs)/cols);canvas=Image.new('RGB',(cols*300,rows*235),'white');d=ImageDraw.Draw(canvas)
 for j,(im,label) in enumerate(thumbs):
  x=(j%cols)*300;y=(j//cols)*235;canvas.paste(im,(x+(300-im.width)//2,y+4));d.text((x+10,y+211),'Boro '+label,fill='black')
 canvas.save(out/'contact-sheet.jpg',quality=90)
print(json.dumps({k:v for k,v in report.items() if k!='camera_matches'},indent=2))
