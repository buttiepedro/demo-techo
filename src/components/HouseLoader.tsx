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
        ${Array.from({ length: 8 }, (_, index) => `
          @keyframes techoBrick${index + 1} {
            0%, ${index * 5}% {
              opacity: 0;
              transform: translateY(8px) scale(0.85);
            }
            ${index * 5 + 8}%, 85% {
              opacity: 1;
              transform: translateY(0) scale(1);
            }
            95%, 100% {
              opacity: 0;
              transform: translateY(-4px) scale(0.9);
            }
          }

          .b-${index + 1} { animation-name: techoBrick${index + 1}; }
        `).join('')}

        @keyframes chimneyIn {
          0%, 65% {
            opacity: 0;
            transform: translateY(6px);
          }
          75%, 85% {
            opacity: 1;
            transform: translateY(0);
          }
          95%, 100% {
            opacity: 0;
            transform: translateY(-4px);
          }
        }

        @keyframes roofDraw {
          0%, 45% {
            opacity: 0;
            stroke-dashoffset: 1;
          }
          63%, 85% {
            opacity: 1;
            stroke-dashoffset: 0;
          }
          95%, 100% {
            opacity: 0;
            stroke-dashoffset: 1;
          }
        }

        .ladrillo {
          transform-box: fill-box;
          transform-origin: center;
          animation-duration: 2.6s;
          animation-timing-function: cubic-bezier(0.34, 1.56, 0.64, 1);
          animation-iteration-count: infinite;
        }

        .chimenea {
          transform-box: fill-box;
          transform-origin: bottom center;
          animation: chimneyIn 2.6s cubic-bezier(0.34, 1.56, 0.64, 1) infinite;
        }

        .techo-line {
          stroke-dasharray: 1;
          stroke-dashoffset: 1;
          animation: roofDraw 2.6s cubic-bezier(0.4, 0, 0.2, 1) infinite;
        }
      `}</style>

      <svg
        width={pixelSize}
        height={pixelSize}
        viewBox="0 0 100 100"
        fill="none"
        xmlns="http://www.w3.org/2000/svg"
        className="text-[#203469]"
      >
        <path
          d="M 66 25 V 16 Q 66 14 68 14 H 73.2 Q 75.2 14 75.2 16 V 33 Z"
          fill="currentColor"
          className="chimenea"
        />

        <path
          d="M 13.5 41.5 L 49.5 12 L 85.2 41.5"
          pathLength="1"
          stroke="currentColor"
          strokeWidth="7"
          strokeLinecap="round"
          strokeLinejoin="round"
          className="techo-line"
        />

        <rect x="18" y="45" width="14" height="11.5" rx="2" fill="currentColor" className="ladrillo b-6" />
        <rect x="34.7" y="45" width="21.6" height="11.5" rx="2" fill="currentColor" className="ladrillo b-7" />
        <rect x="59.2" y="45" width="21.6" height="11.5" rx="2" fill="currentColor" className="ladrillo b-8" />

        <path
          d="M 20 59.2 H 54.3 Q 56.3 59.2 56.3 61.2 V 69.2 Q 56.3 71.2 54.3 71.2 H 44.6 V 66.5 Q 44.6 64.5 42.6 64.5 H 34 Q 32 64.5 32 66.5 V 71.2 H 20 Q 18 71.2 18 69.2 V 61.2 Q 18 59.2 20 59.2 Z"
          fill="currentColor"
          className="ladrillo b-4"
        />
        <rect x="70.8" y="59.2" width="10" height="12" rx="2" fill="currentColor" className="ladrillo b-5" />

        <path d="M 20 74 H 32 V 85.5 H 20 Q 18 85.5 18 83.5 V 76 Q 18 74 20 74 Z" fill="currentColor" className="ladrillo b-1" />
        <path d="M 44.6 74 H 62.1 Q 64.1 74 64.1 76 V 83.5 Q 64.1 85.5 62.1 85.5 H 44.6 Z" fill="currentColor" className="ladrillo b-2" />
        <rect x="67" y="74" width="13.8" height="11.5" rx="2" fill="currentColor" className="ladrillo b-3" />
      </svg>

      {text && (
        <span className="text-xs font-medium tracking-wide text-slate-500 animate-pulse">
          {text}
        </span>
      )}
    </div>
  )
}
