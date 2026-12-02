import { useLocation, useNavigate } from 'react-router-dom';

/** Repositório público do projeto (README com fontes e metodologia, contrato da API). */
const REPO_URL = 'https://github.com/BRCHAIN-SQUAD-45/SADIIN';

export function Footer() {
  const location = useLocation();
  const navigate = useNavigate();

  const goToHomeAnchor = (hash: string) => (e: React.MouseEvent<HTMLAnchorElement>) => {
    e.preventDefault();
    if (location.pathname !== '/') {
      navigate(`/#${hash}`);
      return;
    }
    document.getElementById(hash)?.scrollIntoView({ behavior: 'smooth' });
  };

  return (
    <footer className="site-footer" id="sobre">
      <div className="section-width footer-content">
        <div className="footer-brand">
          <div className="brand white">
            <span className="brand-symbol">
              <i />
              <i />
              <i />
              <i />
            </span>
            <strong>
              BR<span>chain</span>
            </strong>
          </div>
          <p>Tecnologia para aproximar pessoas de informações públicas de saúde.</p>
        </div>

        <div>
          <strong>Portal</strong>
          <a href="#servicos" onClick={goToHomeAnchor('servicos')}>
            Serviços de saúde
          </a>
          <a href="#indicadores" onClick={goToHomeAnchor('indicadores')}>
            Indicadores
          </a>
          <a href="#fontes" onClick={goToHomeAnchor('fontes')}>
            Fontes de dados
          </a>
        </div>

        <div>
          <strong>Transparência</strong>
          <a
            href={`${REPO_URL}#fontes-oficiais-de-dados`}
            target="_blank"
            rel="noopener noreferrer"
          >
            Metodologia e fontes
          </a>
          <a
            href={`${REPO_URL}/blob/main/frontend/docs/API_CONTRACT.md`}
            target="_blank"
            rel="noopener noreferrer"
          >
            Documentação técnica
          </a>
        </div>

        <div className="emergency">
          <strong>Em caso de emergência</strong>
          <p>SAMU</p>
          <span>192</span>
        </div>
      </div>

      <div className="copyright section-width">
        <span>
          © {new Date().getFullYear()} BRchain Saúde. Dados públicos para uma saúde mais
          transparente.
        </span>
        <span>Este portal não substitui orientação médica.</span>
      </div>
    </footer>
  );
}
