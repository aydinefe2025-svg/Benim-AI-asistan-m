"""Blind multi-sample experiment orchestrator, independent of the robot backend.
Backend contract: start()->scene id; cycle(scene,sample,nonce)->observation;
stop()->True only if acknowledged. A cycle must transfer, weigh, return and
check zero. Backend MUST enforce motion safety itself. No hardware authorization.
"""
from statistics import mean, stdev
from math import isfinite
from uuid import uuid4

class Controller:
    def __init__(self,backend): self.backend=backend;self.used=False
    def run(self):
        if self.used:return {'status':'REJECTED','reason':'controller already used','stop_acknowledged':False,'cycles':[]}
        self.used=True;log=[];last=-1;session=uuid4().hex
        def force(data):
            if not isinstance(data,(list,tuple)) or len(data)<100 or not all(type(x) in (int,float) and isfinite(x) for x in data):raise ValueError('invalid force samples')
            if stdev(data)>.003:raise ValueError('unstable force')
            return mean(data)
        def observe(sample):
            nonlocal last
            nonce=f'{session}-{len(log)+1}'
            r=self.backend.cycle(scene,sample,nonce)
            if (r['scene'],r['sample'],r['nonce'])!=(scene,sample,nonce):raise ValueError('scene, request or receipt mismatch')
            if r['measured_sample']!=sample:raise ValueError('sample identity mismatch')
            if not all(r[k] is True for k in ('pre_empty','only_sample_on_scale','hand_clear','returned_to_slot','post_empty','task_ok')):raise ValueError('incomplete or invalid robot cycle')
            start,end=r['start_tick'],r['end_tick']
            if type(start) is not int or type(end) is not int or not last<start<end:raise ValueError('invalid cycle chronology')
            last=end
            a,b,c=map(force,(r['zero_pre_N'],r['loaded_N'],r['zero_post_N']))
            if max(abs(a),abs(c))>.03 or abs(a-c)>.003:raise ValueError('zero error or drift')
            net=(b-(a+c)/2)/.00981
            if not isfinite(net) or not 0<net<=200:raise ValueError('net force outside experimental range')
            log.append({'sample':sample,'nonce':nonce,'start_tick':start,'end_tick':end,'net_g':net,'zero_pre_N':a,'zero_post_N':c})
            return net
        try:
            scene=self.backend.start()
            if not isinstance(scene,str) or not scene:raise ValueError('invalid scene ID')
            pre=observe('reference')
            if not 45<=pre<=55:raise ValueError('reference outside range')
            gain=50/pre
            results={}
            for sample in ('sample_A','sample_B'):
                vals=[observe(sample)*gain for _ in range(3)]
                if max(vals)-min(vals)>.5:raise ValueError('repeat disagreement')
                results[sample]={'mass_g':mean(vals),'repeat_std_g':stdev(vals),'replicates_g':vals}
            post=observe('reference')*gain
            if abs(post-50)>.5:raise ValueError('reference drift')
            return {'status':'ACCEPTED','scene':scene,'gain':gain,'reference_post_g':post,'cycles':log,'results':results}
        except Exception as exc:
            try:ack=self.backend.stop() is True
            except Exception:ack=False
            return {'status':'REJECTED','reason':str(exc),'stop_acknowledged':ack,'cycles':log}
