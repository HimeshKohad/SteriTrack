import type { SVGProps } from 'react'

export default function ClosedTruck({ moving = false, className = '', ...props }: SVGProps<SVGSVGElement> & { moving?: boolean }) {
  return <svg viewBox="0 0 160 104" fill="none" shapeRendering="geometricPrecision" aria-hidden="true" className={`closed-truck ${moving ? 'is-driving' : ''} ${className}`} {...props}>
    <ellipse cx="79" cy="91" rx="66" ry="4" fill="currentColor" opacity=".15" />
    <g className="truck-body">
      <rect x="10" y="19" width="88" height="53" rx="5" fill="#234B74" stroke="#8FB8E8" strokeWidth="2" />
      <path d="M17 25H90M18 64H90" stroke="#8FB8E8" strokeOpacity=".4" strokeWidth="1.5" />
      <path d="M99 37H122L143 57V74H99Z" fill="#397BA4" stroke="#A5CEED" strokeWidth="2" strokeLinejoin="round" />
      <path d="M106 43H119L132 56H106Z" fill="#C8E5EF" />
      <path d="M105 61H111M120 60V72" stroke="#C0DAF1" strokeWidth="1.5" strokeLinecap="round" />
      <path d="M15 74H142" stroke="#B5C8D9" strokeWidth="5" strokeLinecap="round" />
      <rect x="138" y="63" width="7" height="5" rx="1" fill="#FFDB93" /><rect x="8" y="62" width="4" height="7" rx="1" fill="#EB8A91" />
      <path d="m44 38-7 11h9l5-7h7l4-7H50l-7 10" fill="#54E3C0" />
    </g>
    {[37, 119].map((x) => <g className="truck-wheel" key={x}><circle cx={x} cy="79" r="11" fill="#111B28" stroke="#9AAFC6" strokeWidth="2" /><circle cx={x} cy="79" r="5" fill="#8BA7C1" /><path d={`M${x} 73V85M${x - 6} 79H${x + 6}`} stroke="#243E57" strokeWidth="1.5" /></g>)}
  </svg>
}
