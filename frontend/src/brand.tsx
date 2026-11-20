export function BrandMark({ size = 32 }: { size?: number }) {
  return (
    <img
      className="thraeds-mark"
      src="/thraeds.svg"
      width={size}
      height={size}
      alt=""
      aria-hidden="true"
    />
  );
}
