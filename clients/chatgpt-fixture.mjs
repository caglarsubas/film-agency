// Synthetic read receipt shared by offline tests only.
export const context={
  project:'D01',work:'D01-S04',shot:'PILOT480',scene:'S04',revision:'v3',synthetic:true,
  context_id:'a'.repeat(64),rule_count:85,active_count:70,
  allowed:false,requires_director:true,native_inference:false,paid_fallback:false,submissions:0,
  max_live_spend_usd:'0',proposals_enabled:false,proposal_version:0,proposals:[],
  brief:'One continuous locked wide shot on a ferry pier in daylight. A lone adult in a '+
    'blue coat stands behind a yellow line, both shoes visible and still. The passenger '+
    'raises a red ticket with the right hand, then lowers it. A white ferry moves '+
    'steadily from left to right behind the passenger. No cuts, text or logos.',
  rules:[
    {id:'1.1',title:'Mekânsal süreklilik, göreli konumlar ve bakış yönü'},
    {id:'1.3',title:'Hareketin başlangıcı, gelişimi ve sonucu'},
    {id:'1.5',title:'Hız, yön ve fiziksel ivme'},
    {id:'7.1',title:'Görüş noktası ve kadraj'},
    {id:'16.2',title:'Çekim öncesi kabul'},
  ],
  previous_reviews:[{revision:'v2',result:'checks_passed',finding:null},
    {revision:'v1',result:'revise',finding:'missing_gaze_and_exit'}],
}
