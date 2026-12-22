/** @type {import('next').NextConfig} */
const nextConfig = {
  // Servidor Node autocontido: a imagem final não leva node_modules inteiro (ADR 0015, spike).
  output: "standalone",
  // Mesmas URLs, com barra final, do Django (ADR 0015, spike).
  trailingSlash: true,
  // Sem `next/image` no front: desliga o `/_next/image`, que o servidor atende por padrão (P-31).
  images: { unoptimized: true },
};

export default nextConfig;
