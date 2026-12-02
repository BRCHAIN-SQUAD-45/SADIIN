/**
 * Regras do modo demonstração (MSW) que imitam o back-end real sem inventar dados:
 * busca tolerante a erros de digitação (#99) e localização por CEP/GPS (#100).
 */
import type { CityItem, UnitDetail } from '../api/types';
import { citiesByStateFixture } from './fixtures/meta';

export const norm = (s: string) =>
  s
    .normalize('NFD')
    .replace(/[\u0300-\u036f]/g, '')
    .toLowerCase()
    .trim();

/** Distância de Levenshtein (inserção, remoção ou troca de uma letra). */
export function distanciaEdicao(a: string, b: string): number {
  let anterior = Array.from({ length: b.length + 1 }, (_, j) => j);
  for (let i = 1; i <= a.length; i++) {
    const atual = [i];
    for (let j = 1; j <= b.length; j++) {
      const troca = anterior[j - 1]! + (a[i - 1] === b[j - 1] ? 0 : 1);
      atual.push(Math.min(anterior[j]! + 1, atual[j - 1]! + 1, troca));
    }
    anterior = atual;
  }
  return anterior[b.length]!;
}

/**
 * Nome mais parecido com o que foi digitado ("diprona" → "Dipirona"), ou `undefined`.
 * Compara com o nome inteiro e com cada palavra; tolera 1 erro a cada 4 letras.
 */
export function termoParecido(digitado: string, nomes: string[]): string | undefined {
  const q = norm(digitado);
  if (q.length < 4) return undefined;
  const limite = Math.max(1, Math.floor(q.length / 4));
  let melhor: { nome: string; distancia: number } | undefined;
  for (const nome of nomes) {
    const partes = [norm(nome), ...norm(nome).split(/\s+/)];
    const distancia = Math.min(...partes.map((p) => distanciaEdicao(q, p)));
    if (distancia <= limite && (!melhor || distancia < melhor.distancia)) {
      melhor = { nome, distancia };
    }
  }
  return melhor?.nome;
}

const CIDADES: CityItem[] = Object.values(citiesByStateFixture).flat();

/** Faixas de CEP dos Correios (5 primeiros dígitos) das UFs que existem nos dados de demonstração. */
const FAIXAS_CEP: [number, number, string][] = [
  [1000, 19999, 'SP'],
  [20000, 28999, 'RJ'],
  [30000, 39999, 'MG'],
  [40000, 48999, 'BA'],
  [70000, 73699, 'DF'],
];

export const cidadePorIbge = (ibge: string) => CIDADES.find((c) => c.ibge_code === ibge);

/** CEP → município de demonstração (a capital da UF). */
export function cidadePorCep(cep: string): CityItem | undefined {
  const digitos = cep.replace(/\D/g, '');
  if (digitos.length !== 8) return undefined;
  const prefixo = Number(digitos.slice(0, 5));
  const uf = FAIXAS_CEP.find(([ini, fim]) => prefixo >= ini && prefixo <= fim)?.[2];
  return uf ? citiesByStateFixture[uf]?.[0] : undefined;
}

export function cidadePorTexto(texto: string): CityItem | undefined {
  const q = norm(texto);
  return CIDADES.find((c) => q.includes(norm(c.name)));
}

export function cidadeMaisProxima(lat: number, lng: number): CityItem {
  const dist = (c: CityItem) => ((c.lat ?? 0) - lat) ** 2 + ((c.lng ?? 0) - lng) ** 2;
  return CIDADES.reduce((melhor, c) => (dist(c) < dist(melhor) ? c : melhor));
}

/** Só as unidades de demonstração do município: nunca UBS de São Paulo para outra cidade. */
export const unidadesDaCidade = (unidades: UnitDetail[], cidade: CityItem | undefined) =>
  cidade ? unidades.filter((u) => u.uf === cidade.uf && norm(u.city) === norm(cidade.name)) : [];
