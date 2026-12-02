import { describe, expect, it } from 'vitest';
import { cidadePorCep, distanciaEdicao, termoParecido } from './demo';

const get = async (path: string) => {
  const resposta = await fetch(`http://localhost/api/v1${path}`);
  return { status: resposta.status, body: await resposta.json() };
};

describe('Modo demonstração: busca tolerante a erros (#99)', () => {
  it('acha o nome mais parecido', () => {
    expect(distanciaEdicao('diprona', 'dipirona')).toBe(1);
    expect(termoParecido('diprona', ['Paracetamol', 'Dipirona'])).toBe('Dipirona');
    expect(termoParecido('xyzw', ['Dipirona'])).toBeUndefined();
    expect(termoParecido('dip', ['Dipirona'])).toBeUndefined(); // curto demais
  });

  it('GET /medications?q=diprona devolve a Dipirona', async () => {
    const { body } = await get('/medications?q=diprona');
    expect(body.total).toBeGreaterThan(0);
    expect(body.items[0].name).toBe('Dipirona');
  });

  it('GET /search sugere "Dipirona" para "diprona"', async () => {
    const { body } = await get('/search?q=diprona&type=medications');
    expect(body.matched_term).toBe('Dipirona');
    expect(body.results.medications[0].name).toBe('Dipirona');
  });

  it('busca exata não ganha sugestão', async () => {
    const { body } = await get('/search?q=dipirona&type=medications');
    expect(body.matched_term).toBeUndefined();
  });
});

describe('Modo demonstração: CEP e UBS da cidade certa (#100)', () => {
  it('CEP de Brasília resolve para Brasília (DF)', async () => {
    expect(cidadePorCep('70040-010')?.name).toBe('Brasília');
    const { status, body } = await get('/locations/geocode?q=70040010');
    expect(status).toBe(200);
    expect(body).toMatchObject({ ibgeCode: '5300108', uf: 'DF', cityName: 'Brasília' });
  });

  it('CEP fora dos dados de demonstração responde 404, não São Paulo', async () => {
    const { status } = await get('/locations/geocode?q=69000-000');
    expect(status).toBe(404);
  });

  it('GPS em Brasília resolve para Brasília', async () => {
    const { body } = await get('/locations/resolve?lat=-15.76&lng=-47.88');
    expect(body).toEqual({ ibgeCode: '5300108', uf: 'DF', cityName: 'Brasília' });
  });

  it('Brasília não recebe UBS de São Paulo', async () => {
    const porCidade = await get('/ubs/nearby?city_ibge=5300108');
    const porGps = await get('/ubs/nearby?lat=-15.76&lng=-47.88');
    const lista = await get('/ubs?city_ibge=5300108');
    expect(porCidade.body).toEqual([]);
    expect(porGps.body).toEqual([]);
    expect(lista.body.items).toEqual([]);
  });

  it('São Paulo continua com as UBS de demonstração', async () => {
    const { body } = await get('/ubs/nearby?city_ibge=3550308');
    expect(body.length).toBeGreaterThan(0);
    expect(body.every((u: { uf: string }) => u.uf === 'SP')).toBe(true);
  });
});
