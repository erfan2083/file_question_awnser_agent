import React, { useId } from 'react';

const BrandLogo = ({ size = 36, glow = false, animated = false, className = '' }) => {
  const uid = useId().replace(/:/g, '');
  const bgId = `kf-bg-${uid}`;
  const borderId = `kf-border-${uid}`;
  const backOrbitId = `kf-back-${uid}`;
  const leftFacetId = `kf-left-${uid}`;
  const rightFacetId = `kf-right-${uid}`;
  const frontOrbitId = `kf-front-${uid}`;

  const classes = [
    'brand-logo-svg',
    glow ? 'brand-logo-glow' : '',
    animated ? 'brand-logo-animated' : '',
    className,
  ]
    .filter(Boolean)
    .join(' ');

  return (
    <svg
      width={size}
      height={size}
      viewBox="0 0 64 64"
      fill="none"
      xmlns="http://www.w3.org/2000/svg"
      className={classes}
      aria-hidden="true"
    >
      <defs>
        <radialGradient id={bgId} cx="35%" cy="28%" r="78%">
          <stop offset="0%" stopColor="#182235" />
          <stop offset="100%" stopColor="#080d15" />
        </radialGradient>
        <linearGradient id={borderId} x1="0%" y1="0%" x2="100%" y2="100%">
          <stop offset="0%" stopColor="#fcd7a7" stopOpacity="0.55" />
          <stop offset="50%" stopColor="#f4a553" stopOpacity="0.28" />
          <stop offset="100%" stopColor="#c6572f" stopOpacity="0.45" />
        </linearGradient>
        <linearGradient id={backOrbitId} x1="0%" y1="0%" x2="100%" y2="0%">
          <stop offset="0%" stopColor="#c6572f" />
          <stop offset="100%" stopColor="#f4a553" />
        </linearGradient>
        <linearGradient id={leftFacetId} x1="20%" y1="0%" x2="85%" y2="100%">
          <stop offset="0%" stopColor="#e8923e" />
          <stop offset="100%" stopColor="#b84d25" />
        </linearGradient>
        <linearGradient id={rightFacetId} x1="15%" y1="0%" x2="90%" y2="100%">
          <stop offset="0%" stopColor="#fde2ba" />
          <stop offset="100%" stopColor="#f4a553" />
        </linearGradient>
        <linearGradient id={frontOrbitId} x1="0%" y1="0%" x2="100%" y2="0%">
          <stop offset="0%" stopColor="#fff4e2" />
          <stop offset="48%" stopColor="#f4a553" />
          <stop offset="100%" stopColor="#c6572f" />
        </linearGradient>
      </defs>

      <rect
        x="2"
        y="2"
        width="60"
        height="60"
        rx="16"
        fill={`url(#${bgId})`}
        stroke={`url(#${borderId})`}
        strokeWidth="1.25"
      />

      {/* Back orbital arc behind the central prism */}
      <g transform="rotate(-22 32 35.5)" opacity="0.72">
        <path
          d="M 9.5 35.5 A 22.5 8.5 0 0 1 54.5 35.5"
          stroke={`url(#${backOrbitId})`}
          strokeWidth="2.5"
          strokeLinecap="round"
        />
      </g>

      {/* Central Knowledge Prism */}
      <path
        d="M 20.5 23 C 20.5 21.3 22 20.3 23.5 21 L 32 25.2 L 32 49.5 L 22.3 44.8 C 21.2 44.2 20.5 43.1 20.5 41.8 Z"
        fill={`url(#${leftFacetId})`}
      />
      <path
        d="M 43.5 23 C 43.5 21.3 42 20.3 40.5 21 L 32 25.2 L 32 49.5 L 41.7 44.8 C 42.8 44.2 43.5 43.1 43.5 41.8 Z"
        fill={`url(#${rightFacetId})`}
      />
      <line
        x1="32"
        y1="24.5"
        x2="32"
        y2="49"
        stroke="#fff6e8"
        strokeWidth="1.15"
        strokeLinecap="round"
        opacity="0.9"
      />

      {/* Front accretion flow ribbon */}
      <g transform="rotate(-22 32 35.5)">
        <path
          d="M 54.5 35.5 A 22.5 8.5 0 0 1 9.5 35.5"
          stroke={`url(#${frontOrbitId})`}
          strokeWidth="4"
          strokeLinecap="round"
        />
      </g>

      {/* Orbiting plasma node */}
      <circle cx="15" cy="39.8" r="2.5" fill="#fff4e2" />

      {/* AI Singularity Crown Spark */}
      <path
        d="M 32 9.5 Q 32 14.5 37 14.5 Q 32 14.5 32 19.5 Q 32 14.5 27 14.5 Q 32 14.5 32 9.5 Z"
        fill="#fff5e4"
      />
    </svg>
  );
};

export default BrandLogo;
