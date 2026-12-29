// P-56: avisa o processo pai quando o servidor do Next consegue de fato escutar a porta.
// Sem isso, `esperarNoAr` podia aceitar o 200 de outro servidor que ocupou a porta escolhida.
import { Server } from "node:net";

const escutar = Server.prototype.listen;
Server.prototype.listen = function (...args) {
  this.once("listening", () => {
    if (typeof process.send === "function") process.send({ pronto: true });
  });
  return escutar.apply(this, args);
};
