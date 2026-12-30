import collegeLogoUrl from '../assets/college-logo.webp'

export default function CollegeLogo({
  size = 48,
  eager = true,
  className = '',
  alt = 'RGMCET College Logo',
}) {
  return (
    <img
      src={collegeLogoUrl}
      alt={alt}
      width={256}
      height={255}
      loading={eager ? 'eager' : 'lazy'}
      decoding="async"
      fetchPriority={eager ? 'high' : 'auto'}
      style={{ height: size ? undefined : undefined }}
      className={`object-contain ${className}`}
    />
  )
}
