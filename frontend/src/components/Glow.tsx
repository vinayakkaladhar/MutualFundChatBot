/** Decoration behind the welcome screen: two pale glows that drift slowly. */
export function Glow() {
  return (
    <div
      aria-hidden="true"
      data-part="glow"
      className="pointer-events-none fixed inset-0 -z-10 overflow-hidden"
    >
      <div className="absolute -top-[30vmax] -left-[18vmax] size-[60vmax] animate-drift rounded-full bg-radial-[closest-side] from-primary-container/20 to-transparent" />
      <div className="absolute -right-[16vmax] -bottom-[32vmax] size-[60vmax] animate-drift rounded-full bg-radial-[closest-side] from-primary-container/20 to-transparent [animation-direction:alternate-reverse] [animation-duration:20s]" />
    </div>
  );
}
