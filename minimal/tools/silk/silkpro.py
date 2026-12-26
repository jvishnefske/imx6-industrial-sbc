import sys
import os
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..'))
import pathguard as pg
p=sys.argv[1]; d=pg.read_json(p)
bd=d['board']['design_settings']
bd['defaults'].update({'silk_line_width':0.15,'silk_text_size_h':1.0,'silk_text_size_v':1.0,'silk_text_thickness':0.15,'silk_text_upright':True})
bd['rule_severities'].update({'silk_over_copper':'error','silk_overlap':'error','silk_edge_clearance':'error'})
bd['rules']['min_silk_clearance']=0.1
bd['rules']['min_text_height']=0.8; bd['rules']['min_text_thickness']=0.15
pg.write_json(p, d, indent=2); print('ok')
