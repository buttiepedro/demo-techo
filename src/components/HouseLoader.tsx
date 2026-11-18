interface HouseLoaderProps {
  className?: string
  size?: 'sm' | 'md' | 'lg'
  text?: string
}

export function HouseLoader({ className = '', size = 'md', text }: HouseLoaderProps) {
  const pixelSize = size === 'sm' ? 56 : size === 'lg' ? 96 : 72

  return (
    <div className={`flex flex-col items-center justify-center gap-3.5 ${className}`}>
      <style>{`
        @keyframes brickIn {
          0%, 10% {
            opacity: 0;
            transform: translateY(8px) scale(0.85);
          }
          25%, 82% {
            opacity: 1;
            transform: translateY(0) scale(1);
          }
          95%, 100% {
            opacity: 0;
            transform: translateY(-4px) scale(0.9);
          }
        }

        @keyframes chimneyIn {
          0%, 55% {
            opacity: 0;
            transform: translateY(6px);
          }
          68%, 82% {
            opacity: 1;
            transform: translateY(0);
          }
          95%, 100% {
            opacity: 0;
            transform: translateY(-4px);
          }
        }

        @keyframes roofDraw {
          0%, 65% {
            opacity: 0;
            stroke-dashoffset: 150;
          }
          78%, 82% {
            opacity: 1;
            stroke-dashoffset: 0;
          }
          95%, 100% {
            opacity: 0;
            stroke-dashoffset: 150;
          }
        }

        .ladrillo {
          transform-origin: center;
          animation: brickIn 2.6s cubic-bezier(0.34, 1.56, 0.64, 1) infinite;
        }

        /* Secuencia de construcción desde abajo hacia arriba */
        .b-1 { animation-delay: 0.10s; }
        .b-2 { animation-delay: 0.22s; }
        .b-3 { animation-delay: 0.34s; }
        .b-4 { animation-delay: 0.46s; }
        .b-5 { animation-delay: 0.58s; }
        .b-6 { animation-delay: 0.70s; }
        .b-7 { animation-delay: 0.82s; }
        .b-8 { animation-delay: 0.94s; }

        .chimenea {
          transform-origin: bottom center;
          animation: chimneyIn 2.6s cubic-bezier(0.34, 1.56, 0.64, 1) infinite;
        }

        .techo-line {
          stroke-dasharray: 150;
          stroke-dashoffset: 150;
          animation: roofDraw 2.6s cubic-bezier(0.4, 0, 0.2, 1) infinite;
        }
      `}</style>

      <svg
        width={pixelSize}
        height={pixelSize}
        viewBox="0 0 100 100"
        fill="none"
        xmlns="http://www.w3.org/2000/svg"
        className="text-[#1e3a6d]"
      >
        {/* ============================================================== */}
        {/* CHIMENEA (Detrás del ala derecha del techo)                    */}
        {/* ============================================================== */}
        <path
          d="M 66 18 H 75 V 34 L 66 26 Z"
          fill="currentColor"
          className="chimenea"
        />

        {/* ============================================================== */}
        {/* TECHO (Grosor robusto y esquinas redondeadas)                 */}
        {/* ============================================================== */}
        <path
          d="M 16 43 L 51 13 L 86 43"
          stroke="currentColor"
          strokeWidth="8.5"
          strokeLinecap="round"
          strokeLinejoin="round"
          className="techo-line"
        />

        {/* ============================================================== */}
        {/* FILA 3 (Superior, debajo del techo)                            */}
        {/* ============================================================== */}
        <rect x="21" y="47" width="13" height="10" rx="2" fill="currentColor" className="ladrillo b-6" />
        <rect x="37" y="47" width="20" height="10" rx="2" fill="currentColor" className="ladrillo b-7" />
        <rect x="60" y="47" width="20" height="10" rx="2" fill="currentColor" className="ladrillo b-8" />

        {/* ============================================================== */}
        {/* FILA 2 (Media, paredes y puerta)                               */}
        {/* ============================================================== */}
        {/* Bloque izquierdo */}
        <rect x="21" y="60" width="13" height="10.5" rx="2" fill="currentColor" className="ladrillo b-4" />
        {/* Bloque central a la derecha de la puerta (alineado en x: 42 hasta 57) */}
        <path
          d="M 42 60 H 57 V 70.5 H 42 Z"
          fill="currentColor"
          className="ladrillo b-5"
        />
        {/* Bloque derecho */}
        <rect x="67" y="60" width="13" height="10.5" rx="2" fill="currentColor" className="ladrillo b-5" />

        {/* ============================================================== */}
        {/* FILA 1 (Base / Cimientos con hueco de puerta)                  */}
        {/* ============================================================== */}
        {/* Base izquierda */}
        <rect x="21" y="73" width="13" height="10" rx="2" fill="currentColor" className="ladrillo b-1" />
        {/* Base central: ALINEADA verticalmente con el bloque de la puerta */}
        <rect x="42" y="73" width="22" height="10" rx="2" fill="currentColor" className="ladrillo b-2" />
        {/* Base derecha */}
        <rect x="67" y="73" width="13" height="10" rx="2" fill="currentColor" className="ladrillo b-3" />
      </svg>

      {text && (
        <span className="text-xs font-medium tracking-wide text-slate-500 animate-pulse">
          {text}
        </span>
      )}
    </div>
  )
}
