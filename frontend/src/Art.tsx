const paths = {
  library: "M3 4v16M8 4v16M13 4v16M17 4l4 16",
  search: "M17 10a7 7 0 1 1-14 0 7 7 0 1 1 14 0M15 15l6 6",
  upload: "M12 16V3m-5 5 5-5 5 5M4 15v5h16v-5",
  refresh: "M20 10a8 8 0 1 0 0 5M20 4v6h-6",
  close: "M6 6l12 12M6 18 18 6",
  play: "M6 4v16l13-8z",
  spark: "M10 4Q10 13 2 13Q10 13 10 22Q10 13 18 13Q10 13 10 4ZM19 2v6M16 5h6",
  grid: "M3 3h7v7H3zM14 3h7v7h-7zM3 14h7v7H3zM14 14h7v7h-7z",
  list: "M3 5h2m4 0h12M3 12h2m4 0h12M3 19h2m4 0h12",
};
export function Icon({ name }: { name: keyof typeof paths }) {
  return (
    <svg
      aria-hidden="true"
      width="19"
      height="19"
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      strokeWidth="1.9"
      strokeLinecap="round"
      strokeLinejoin="round"
    >
      <path d={paths[name]} />
    </svg>
  );
}
export function Wave() {
  return (
    <svg
      aria-hidden="true"
      className="wave"
      viewBox="0 0 1100 260"
      preserveAspectRatio="none"
    >
      <defs>
        <linearGradient id="ink">
          <stop stopColor="#7269ff" stopOpacity="0" />
          <stop offset=".58" stopColor="#9784ff" />
          <stop offset="1" stopColor="#66e8ff" />
        </linearGradient>
      </defs>
      {Array.from({ length: 45 }, (_, i) => (
        <path
          key={String(i * 3)}
          d={`M260 ${170 + i * 2} C550 ${200 - i * 5} 586 ${-100 + i * 5} 810 ${65 + i * 1.9} S1050 ${52 - i * 4} 1190 ${i * 4}`}
          stroke="url(#ink)"
          strokeWidth=".85"
          opacity=".58"
          fill="none"
        />
      ))}
    </svg>
  );
}
export function EmptyArt() {
  return (
    <svg aria-hidden="true" width="146" height="94" viewBox="0 0 146 94">
      <rect
        x="34"
        y="17"
        rx="9"
        width="77"
        height="55"
        fill="#dedcff"
        transform="rotate(-12 72 44)"
      />
      <rect
        x="39"
        y="24"
        rx="9"
        width="75"
        height="54"
        fill="#f3f3ff"
        stroke="#acaafa"
        strokeWidth="2"
        transform="rotate(8 76 51)"
      />
      <circle cx="76" cy="51" r="15" fill="#6155e8" />
      <path d="M72 44v14l11-7Z" fill="white" />
      <path
        d="M121 8v14m-7-7h14M13 58h10m-5-5v10"
        stroke="#918aff"
        strokeWidth="2.5"
        strokeLinecap="round"
      />
    </svg>
  );
}
