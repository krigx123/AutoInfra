/**
 * Side-elevation technical drawings of the three machine types in the demonstration facility, drawn with
 * SVG primitives (no external images). Every drawing shares one 720 × 340 coordinate space.
 *
 * `spots` say where a component sits on the drawing, keyed by the component NAME used in the facility
 * data (services/industrial/facility.py). A component with no spot is listed beside the drawing instead
 * of being placed. Positions are illustrative: the facility is a demonstration, so nothing here is a
 * measured physical location. Parts drawn for recognisability but not monitored (e.g. the pump's motor)
 * are labelled "not monitored".
 */

export type Box = { x: number; y: number; w: number; h: number; round?: boolean };
export type Spot = {
  x: number; y: number;         // component marker
  region: Box;                  // highlighted when the component is selected
  label: [number, number];      // label position (a leader line joins it to the marker)
  sensors: Record<string, [number, number]>;  // sensor marker position per measured quantity (glyph of sensorKind)
};
export type ArtKind = "pump" | "motor" | "compressor";
export type Art = { kind: ArtKind; title: string; Drawing: () => React.ReactElement; spots: Record<string, Spot> };

export const VIEW = { w: 720, h: 340 };

const body = "fill-paper-2 stroke-rule-2";
const line = "stroke-muted";
const cut = "stroke-ink-2";

function Fins({ x, y, w, h, step = 11 }: { x: number; y: number; w: number; h: number; step?: number }) {
  const ys: number[] = [];
  for (let v = y + step; v < y + h - 4; v += step) ys.push(v);
  return <g>{ys.map((v) => <line key={v} x1={x + 6} x2={x + w - 6} y1={v} y2={v} className={line} strokeWidth="1" />)}</g>;
}

/** Totally enclosed fan-cooled motor body: fan cowl on the left, finned frame, terminal box, feet. */
function MotorBody({ x, w, cy = 180, h = 110, cowl = true, feetY = 280 }: { x: number; w: number; cy?: number; h?: number; cowl?: boolean; feetY?: number }) {
  const y = cy - h / 2;
  return (
    <g>
      {cowl && <path d={`M${x} ${y + 12} h-22 q-8 0 -8 10 v${h - 44} q0 10 8 10 h22 z`} className={body} strokeWidth="1.5" />}
      {cowl && [0, 1, 2, 3].map((i) => <line key={i} x1={x - 26} x2={x - 4} y1={y + 26 + i * 18} y2={y + 26 + i * 18} className={line} strokeWidth="1" />)}
      <rect x={x} y={y} width={w} height={h} rx="10" className={body} strokeWidth="1.5" />
      <Fins x={x} y={y} w={w} h={h} />
      <rect x={x + w * 0.4} y={y - 22} width={w * 0.24} height={22} rx="3" className={body} strokeWidth="1.5" />
      <rect x={x + 18} y={y + h} width={34} height={feetY - (y + h)} className={body} strokeWidth="1.5" />
      <rect x={x + w - 52} y={y + h} width={34} height={feetY - (y + h)} className={body} strokeWidth="1.5" />
    </g>
  );
}

function Coupling({ cx, cy = 180 }: { cx: number; cy?: number }) {
  return (
    <g>
      <rect x={cx - 20} y={cy - 22} width={18} height={44} rx="3" className={body} strokeWidth="1.5" />
      <rect x={cx + 2} y={cy - 22} width={18} height={44} rx="3" className={body} strokeWidth="1.5" />
      {[-12, 0, 12].map((d) => <line key={d} x1={cx - 2} x2={cx + 2} y1={cy + d} y2={cy + d} className={cut} strokeWidth="2" />)}
      <rect x={cx - 26} y={cy - 30} width={52} height={60} rx="4" className="fill-none stroke-rule-2" strokeDasharray="3 3" strokeWidth="1" />
    </g>
  );
}

function Shaft({ x1, x2, cy = 180, r = 7 }: { x1: number; x2: number; cy?: number; r?: number }) {
  return <rect x={x1} y={cy - r} width={x2 - x1} height={r * 2} className="fill-paper-3 stroke-ink-2" strokeWidth="1.25" />;
}

function BearingHousing({ cx, cy = 180 }: { cx: number; cy?: number }) {
  return (
    <g>
      <rect x={cx - 20} y={cy - 26} width={40} height={52} rx="6" className={body} strokeWidth="1.5" />
      <circle cx={cx} cy={cy} r={15} className="fill-none stroke-ink-2" strokeWidth="1.25" />
      {Array.from({ length: 8 }, (_, i) => {
        const a = (i * Math.PI) / 4;
        return <circle key={i} cx={cx + 11 * Math.cos(a)} cy={cy + 11 * Math.sin(a)} r={2.6} className="fill-muted" />;
      })}
    </g>
  );
}

function Base({ x1, x2, y = 280 }: { x1: number; x2: number; y?: number }) {
  return (
    <g>
      <rect x={x1} y={y} width={x2 - x1} height={12} className={body} strokeWidth="1.5" />
      {Array.from({ length: Math.floor((x2 - x1) / 60) }, (_, i) => <line key={i} x1={x1 + 30 + i * 60} x2={x1 + 30 + i * 60} y1={y} y2={y + 12} className={line} strokeWidth="1" />)}
    </g>
  );
}

/** Spiral volute casing with a cut-away impeller. Backswept vanes for a centrifugal machine. */
function Volute({ cx, cy, r, vanes = 6 }: { cx: number; cy: number; r: number; vanes?: number }) {
  const spiral = `M${cx + r * 0.1} ${cy - r} A ${r} ${r} 0 1 1 ${cx - r * 0.55} ${cy - r * 0.83}`;
  return (
    <g>
      <circle cx={cx} cy={cy} r={r} className={body} strokeWidth="1.5" />
      <path d={spiral} className="fill-none stroke-rule-2" strokeWidth="1" />
      <circle cx={cx} cy={cy} r={r * 0.56} className="fill-paper-3 stroke-ink-2" strokeDasharray="4 3" strokeWidth="1.25" />
      {Array.from({ length: vanes }, (_, i) => {
        const a = (i * 2 * Math.PI) / vanes;
        const r0 = r * 0.14, r1 = r * 0.52;
        const x0 = cx + r0 * Math.cos(a), y0 = cy + r0 * Math.sin(a);
        const x1 = cx + r1 * Math.cos(a + 0.7), y1 = cy + r1 * Math.sin(a + 0.7);
        const qx = cx + r1 * 0.75 * Math.cos(a + 0.15), qy = cy + r1 * 0.75 * Math.sin(a + 0.15);
        return <path key={i} d={`M${x0} ${y0} Q ${qx} ${qy} ${x1} ${y1}`} className="fill-none stroke-ink-2" strokeWidth="1.5" />;
      })}
      <circle cx={cx} cy={cy} r={r * 0.12} className="fill-paper-2 stroke-ink-2" strokeWidth="1.25" />
    </g>
  );
}

function Arrow({ x1, y1, x2, y2, text, tx, ty, anchor = "start" }: { x1: number; y1: number; x2: number; y2: number; text: string; tx: number; ty: number; anchor?: "start" | "middle" | "end" }) {
  const a = Math.atan2(y2 - y1, x2 - x1);
  const h = (d: number) => `${x2 - 8 * Math.cos(a + d)},${y2 - 8 * Math.sin(a + d)}`;
  return (
    <g>
      <line x1={x1} y1={y1} x2={x2} y2={y2} className="stroke-cool" strokeWidth="1.5" />
      <polygon points={`${x2},${y2} ${h(0.45)} ${h(-0.45)}`} className="fill-cool" />
      <text x={tx} y={ty} textAnchor={anchor} className="fill-muted text-[11px]">{text}</text>
    </g>
  );
}

function Note({ x, y, children, anchor = "middle" }: { x: number; y: number; children: string; anchor?: "start" | "middle" | "end" }) {
  return <text x={x} y={y} textAnchor={anchor} className="fill-muted text-[11px] italic">{children}</text>;
}

// ------------------------------------------------------------------------------------------------ pump
function PumpDrawing() {
  return (
    <g>
      <Base x1={30} x2={700} />
      <MotorBody x={60} w={160} />
      <Note x={140} y={310}>drive motor · not monitored</Note>
      <Shaft x1={220} x2={560} />
      <Coupling cx={262} />
      {/* bearing frame (pedestal) with both pump bearings */}
      <path d="M305 148 h170 v64 h-170 z" className={body} strokeWidth="1.5" />
      <path d="M325 212 v68 M455 212 v68" className="stroke-rule-2" strokeWidth="1.5" />
      <rect x={325} y={212} width={130} height={68} className="fill-paper-2 stroke-rule-2" strokeWidth="1.5" opacity="0.6" />
      <Shaft x1={305} x2={475} />
      <BearingHousing cx={335} />
      <BearingHousing cx={445} />
      {/* volute casing, discharge up, axial suction to the right */}
      <rect x={598} y={52} width={40} height={60} className={body} strokeWidth="1.5" />
      <rect x={590} y={44} width={56} height={10} rx="2" className={body} strokeWidth="1.5" />
      <rect x={655} y={158} width={40} height={44} className={body} strokeWidth="1.5" />
      <rect x={693} y={150} width={10} height={60} rx="2" className={body} strokeWidth="1.5" />
      <Volute cx={575} cy={180} r={82} />
      <path d="M540 262 h70 v18 h-70 z" className={body} strokeWidth="1.5" />
      <Arrow x1={618} y1={40} x2={618} y2={14} text="discharge → process heat exchangers" tx={612} ty={14} anchor="end" />
      <Arrow x1={716} y1={180} x2={706} y2={180} text="" tx={0} ty={0} />
      <Note x={700} y={236} anchor="end">suction</Note>
    </g>
  );
}

const PUMP: Art = {
  kind: "pump", title: "End-suction centrifugal pump with motor, coupling, bearing frame and volute casing", Drawing: PumpDrawing,
  spots: {
    "Motor coupling": { x: 262, y: 180, region: { x: 234, y: 148, w: 56, h: 64 }, label: [262, 70], sensors: { V: [248, 132], T: [276, 132] } },
    "Drive-end bearing": { x: 335, y: 180, region: { x: 313, y: 152, w: 44, h: 56 }, label: [335, 100], sensors: { V: [322, 134], T: [348, 134] } },
    "Shaft": { x: 390, y: 180, region: { x: 360, y: 171, w: 62, h: 18 }, label: [390, 326], sensors: { X: [378, 232], N: [402, 232] } },
    "Non-drive-end bearing": { x: 445, y: 180, region: { x: 423, y: 152, w: 44, h: 56 }, label: [460, 70], sensors: { V: [432, 134], T: [458, 134] } },
    "Impeller": { x: 575, y: 180, region: { x: 527, y: 132, w: 96, h: 96, round: true }, label: [560, 326], sensors: { P: [584, 80], F: [652, 80] } },
  },
};

// ------------------------------------------------------------------------------------------------ motor
function MotorDrawing() {
  return (
    <g>
      <Base x1={90} x2={600} y={288} />
      <MotorBody x={160} w={370} cy={180} h={140} feetY={288} />
      {/* end shields */}
      <rect x={150} y={130} width={18} height={100} rx="5" className={body} strokeWidth="1.5" />
      <rect x={522} y={130} width={18} height={100} rx="5" className={body} strokeWidth="1.5" />
      {/* cut-away window: stator windings and squirrel-cage rotor */}
      <rect x={238} y={122} width={214} height={116} rx="4" className="fill-paper-3 stroke-ink-2" strokeDasharray="5 3" strokeWidth="1.25" />
      {[[246, 128], [246, 214]].map(([x, y]) => (
        <g key={y}>
          <rect x={x} y={y} width={198} height={18} className="fill-paper-2 stroke-ink-2" strokeWidth="1" />
          {Array.from({ length: 16 }, (_, i) => <line key={i} x1={x + 6 + i * 12} x2={x + 12 + i * 12} y1={y + 17} y2={y + 1} className={line} strokeWidth="1.2" />)}
        </g>
      ))}
      <rect x={262} y={156} width={166} height={48} className="fill-paper-2 stroke-ink-2" strokeWidth="1.25" />
      {Array.from({ length: 12 }, (_, i) => <line key={i} x1={272 + i * 13} x2={272 + i * 13} y1={158} y2={202} className={line} strokeWidth="1.5" />)}
      <Shaft x1={140} x2={650} r={8} />
      <rect x={600} y={168} width={26} height={5} className="fill-ink-2" />
      <Note x={345} y={116}>cut-away view</Note>
      <Arrow x1={656} y1={180} x2={700} y2={180} text="to conveyor gearbox" tx={704} ty={204} anchor="end" />
    </g>
  );
}

const MOTOR: Art = {
  kind: "motor", title: "Totally enclosed fan-cooled induction motor, cut away to show the stator windings and the rotor", Drawing: MotorDrawing,
  spots: {
    "Non-drive-end bearing": { x: 159, y: 180, region: { x: 146, y: 126, w: 26, h: 108 }, label: [110, 60], sensors: { V: [146, 104], T: [176, 104] } },
    "Stator": { x: 345, y: 137, region: { x: 244, y: 126, w: 202, h: 22 }, label: [345, 40], sensors: { T: [404, 137], I: [352, 99] } },
    "Rotor": { x: 345, y: 180, region: { x: 260, y: 154, w: 170, h: 52 }, label: [345, 326], sensors: { N: [620, 156], V: [300, 180] } },
    "Drive-end bearing": { x: 531, y: 180, region: { x: 518, y: 126, w: 26, h: 108 }, label: [580, 60], sensors: { V: [518, 104], T: [548, 104] } },
  },
};

// ------------------------------------------------------------------------------------------------ compressor
function CompressorDrawing() {
  return (
    <g>
      <Base x1={20} x2={690} />
      <MotorBody x={50} w={170} />
      <Shaft x1={220} x2={520} />
      <Coupling cx={258} />
      {/* bearing housing on a pedestal */}
      <rect x={290} y={150} width={110} height={60} rx="6" className={body} strokeWidth="1.5" />
      <rect x={305} y={210} width={80} height={70} className="fill-paper-2 stroke-rule-2" strokeWidth="1.5" opacity="0.6" />
      <BearingHousing cx={318} />
      <BearingHousing cx={372} />
      {/* scroll casing, tangential discharge up, axial bell-mouth inlet to the right */}
      <rect x={452} y={56} width={44} height={56} className={body} strokeWidth="1.5" />
      <rect x={444} y={48} width={60} height={10} rx="2" className={body} strokeWidth="1.5" />
      <path d="M605 150 L660 128 L660 232 L605 210 Z" className={body} strokeWidth="1.5" />
      <Volute cx={530} cy={180} r={85} vanes={8} />
      <path d="M490 262 h80 v18 h-80 z" className={body} strokeWidth="1.5" />
      <Arrow x1={474} y1={44} x2={474} y2={16} text="discharge → plant air header" tx={482} ty={22} />
      <Arrow x1={712} y1={180} x2={666} y2={180} text="air in" tx={712} ty={168} anchor="end" />
    </g>
  );
}

const COMPRESSOR: Art = {
  kind: "compressor", title: "Single-stage centrifugal compressor driven by a motor through a coupling", Drawing: CompressorDrawing,
  spots: {
    "Drive motor": { x: 135, y: 180, region: { x: 46, y: 122, w: 178, h: 118 }, label: [135, 326], sensors: { I: [138, 114], T: [92, 180] } },
    "Coupling": { x: 258, y: 180, region: { x: 230, y: 148, w: 56, h: 64 }, label: [250, 70], sensors: { V: [244, 132], T: [272, 132] } },
    "Bearings": { x: 345, y: 180, region: { x: 294, y: 152, w: 102, h: 56 }, label: [345, 96], sensors: { V: [332, 134], T: [358, 134] } },
    "Shaft": { x: 420, y: 180, region: { x: 400, y: 171, w: 44, h: 18 }, label: [410, 326], sensors: { X: [410, 230], N: [434, 230] } },
    "Compressor stage": { x: 530, y: 180, region: { x: 480, y: 130, w: 100, h: 100, round: true }, label: [600, 326], sensors: { P: [440, 84], T: [508, 84] } },
  },
};

/** The drawing for a machine, chosen from its type text; null when no drawing fits (then nothing is drawn). */
export function artFor(machineType: string): Art | null {
  const t = machineType.toLowerCase();
  if (t.includes("pump")) return PUMP;
  if (t.includes("compressor")) return COMPRESSOR;
  if (t.includes("motor")) return MOTOR;
  return null;
}
