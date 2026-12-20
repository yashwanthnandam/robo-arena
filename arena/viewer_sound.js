/* Sounds made in the browser, no audio files. Silent until on(true), which must come from a click. */
function makeSound(){
let c=null,out,noise,motors=[],hum,blade,live=false;
function build(){c=new AudioContext();out=c.createGain();out.gain.value=0;const squash=c.createDynamicsCompressor();out.connect(squash).connect(c.destination);
  noise=c.createBuffer(1,c.sampleRate*2,c.sampleRate);const d=noise.getChannelData(0);for(let i=0;i<d.length;i++)d[i]=Math.random()*2-1;
  for(const pan of[-.45,.45]){const a=c.createOscillator(),b=c.createOscillator(),f=c.createBiquadFilter(),g=c.createGain(),p=c.createStereoPanner();a.type='sawtooth';b.type='square';b.detune.value=9;f.type='lowpass';f.frequency.value=700;g.gain.value=0;p.pan.value=pan;a.connect(f);b.connect(f);f.connect(g).connect(p).connect(out);a.start();b.start();motors.push({a,b,f,g})}
  const n=loop(),f=c.createBiquadFilter();hum=c.createGain();hum.gain.value=0;f.type='bandpass';f.frequency.value=420;f.Q.value=.6;n.connect(f).connect(hum).connect(out);n.start()}
const loop=()=>{const n=c.createBufferSource();n.buffer=noise;n.loop=true;return n};
const swell=(freq,q,top,rise,fall)=>{const t=c.currentTime,n=loop(),f=c.createBiquadFilter(),g=c.createGain();f.type='bandpass';f.frequency.value=freq;f.Q.value=q;g.gain.setValueAtTime(.0001,t);g.gain.exponentialRampToValueAtTime(top,t+rise);g.gain.exponentialRampToValueAtTime(.0001,t+rise+fall);n.connect(f).connect(g).connect(out);n.start(t,Math.random());n.stop(t+rise+fall+.05)};
const tone=(type,f0,f1,top,len,at=0)=>{const t=c.currentTime+at,o=c.createOscillator(),g=c.createGain();o.type=type;o.frequency.setValueAtTime(f0,t);o.frequency.exponentialRampToValueAtTime(f1,t+len);g.gain.setValueAtTime(top,t);g.gain.exponentialRampToValueAtTime(.0001,t+len);o.connect(g).connect(out);o.start(t);o.stop(t+len)};
return{
  on(v){live=v;if(v&&!c)build();if(c){if(v)c.resume();out.gain.setTargetAtTime(v?.8:0,c.currentTime,.05)}},
  /* spin: wheel speed of each robot in rad/s, rate: playing speed, 0 when paused */
  run(spin,rate){if(!live)return;const t=c.currentTime;motors.forEach((m,i)=>{const w=rate?Math.min(110,spin[i]):0,f=(48+w*2.7)*Math.pow(rate||1,.35);m.a.frequency.setTargetAtTime(f,t,.03);m.b.frequency.setTargetAtTime(f*1.5,t,.03);m.f.frequency.setTargetAtTime(300+w*14,t,.03);m.g.gain.setTargetAtTime(rate?.012+w*.0007:0,t,.04)});hum.gain.setTargetAtTime(rate?.05:.02,t,.2)},
  /* blade: how fast the spinners turn, 0 to 1 */
  whine(v,rate){if(!live)return;const t=c.currentTime;if(!blade){const o=c.createOscillator(),f=c.createBiquadFilter(),g=c.createGain();o.type='sawtooth';f.type='bandpass';f.Q.value=3;g.gain.value=0;o.connect(f).connect(g).connect(out);o.start();blade={o,f,g}}const p=(120+v*520)*Math.pow(rate||1,.35);blade.o.frequency.setTargetAtTime(p,t,.04);blade.f.frequency.setTargetAtTime(p*2,t,.04);blade.g.gain.setTargetAtTime(rate?v*.09:0,t,.05)},
  boom(){if(live){tone('sine',95,24,1,.9);swell(260,.5,.9,.004,.8);swell(1500,.6,.35,.004,.4)}},
  snap(){if(live){swell(3200,1.2,.4,.001,.12);tone('square',900,180,.1,.16);tone('triangle',2600,1500,.12,.4)}},
  hit(s){if(!live)return;const k=Math.min(1,.35+s*.6);swell(2600,.8,.5*k,.002,.09);for(const[f,l]of[[523,.5],[1370,.34],[2210,.22],[3470,.14]])tone('triangle',f*(.97+Math.random()*.06),f*.985,.16*k,l);tone('sine',150,48,.6*k,.18)},
  thud(){if(live){tone('sine',110,36,.8,.3);swell(500,.7,.3,.003,.16)}},
  start(){if(live)for(const[f,at]of[[620,0],[930,.16]])tone('square',f,f,.06,.12,at)},
  cheer(won){if(!live)return;if(won){swell(900,.5,.5,.25,2.6);swell(1900,.9,.22,.4,2);for(let i=0;i<7;i++)tone('sawtooth',300+Math.random()*260,420+Math.random()*320,.012,.5+Math.random()*.7,.1+Math.random()*.9)}else swell(380,.8,.3,.2,1.2)}}}
