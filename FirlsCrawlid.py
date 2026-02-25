import requests
import re
from urllib.parse import urljoin, urlparse
from bs4 import BeautifulSoup
import concurrent.futures
import time
from collections import deque

class URLScraper:
    def __init__(self, start_url, max_urls=1000, max_depth=3, timeout=5):
        """
        Initialise le scraper d'URLs
        
        Args:
            start_url: URL de départ
            max_urls: Nombre maximum d'URLs à collecter
            max_depth: Profondeur maximale de crawl
            timeout: Timeout pour les requêtes HTTP
        """
        self.start_url = start_url
        self.max_urls = max_urls
        self.max_depth = max_depth
        self.timeout = timeout
        self.visited_urls = set()
        self.urls_with_id = set()
        self.base_domain = urlparse(start_url).netloc
        
        # Configuration des headers pour éviter le blocage
        self.headers = {
            'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/91.0.4472.124 Safari/537.36',
            'Accept': 'text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8',
            'Accept-Language': 'fr-FR,fr;q=0.9,en-US;q=0.8,en;q=0.7',
        }
        
    def is_valid_url(self, url):
        """Vérifie si l'URL est valide et appartient au même domaine"""
        parsed = urlparse(url)
        # Vérifie que c'est une URL HTTP/HTTPS valide
        if not parsed.scheme or parsed.scheme not in ['http', 'https']:
            return False
        # Optionnel: limiter au même domaine
        # return parsed.netloc == self.base_domain
        return True
    
    def contains_id_param(self, url):
        """Vérifie si l'URL contient un paramètre 'id'"""
        # Cherche les patterns id=, id/, /id/, ?id=, &id=
        patterns = [
            r'id=',
            r'/id/',
            r'\?id[=/]',
            r'&id=',
            r'id[\?&=/]',
        ]
        
        for pattern in patterns:
            if re.search(pattern, url, re.IGNORECASE):
                return True
        
        # Vérifie aussi dans les fragments d'URL
        parsed = urlparse(url)
        query = parsed.query.lower()
        fragment = parsed.fragment.lower()
        
        return 'id=' in query or 'id=' in fragment
    
    def extract_urls_from_page(self, url, html_content):
        """Extrait toutes les URLs d'une page HTML"""
        soup = BeautifulSoup(html_content, 'html.parser')
        urls = set()
        
        # Extraire les liens des balises <a>
        for link in soup.find_all('a', href=True):
            href = link['href']
            full_url = urljoin(url, href)
            if self.is_valid_url(full_url):
                urls.add(full_url)
        
        # Extraire les liens des balises <link>
        for link in soup.find_all('link', href=True):
            href = link['href']
            full_url = urljoin(url, href)
            if self.is_valid_url(full_url):
                urls.add(full_url)
        
        # Extraire les liens des balises <script>
        for script in soup.find_all('script', src=True):
            src = script['src']
            full_url = urljoin(url, src)
            if self.is_valid_url(full_url):
                urls.add(full_url)
        
        # Extraire les liens des balises <img>
        for img in soup.find_all('img', src=True):
            src = img['src']
            full_url = urljoin(url, src)
            if self.is_valid_url(full_url):
                urls.add(full_url)
        
        # Extraire les URLs des formulaires
        for form in soup.find_all('form', action=True):
            action = form['action']
            full_url = urljoin(url, action)
            if self.is_valid_url(full_url):
                urls.add(full_url)
        
        return urls
    
    def fetch_page(self, url):
        """Récupère le contenu d'une page web"""
        try:
            response = requests.get(
                url, 
                headers=self.headers, 
                timeout=self.timeout,
                allow_redirects=True
            )
            response.raise_for_status()
            
            # Vérifie le type de contenu
            content_type = response.headers.get('content-type', '')
            if 'text/html' in content_type or 'application/xhtml+xml' in content_type:
                return response.text
            else:
                return None
        except Exception as e:
            print(f"Erreur lors de la récupération de {url}: {e}")
            return None
    
    def crawl(self):
        """Exécute le crawl en largeur d'abord (BFS)"""
        queue = deque([(self.start_url, 0)])  # (url, depth)
        
        with concurrent.futures.ThreadPoolExecutor(max_workers=10) as executor:
            future_to_url = {}
            
            while queue and len(self.visited_urls) < self.max_urls:
                # Récupérer la prochaine URL à visiter
                url, depth = queue.popleft()
                
                if url in self.visited_urls or depth > self.max_depth:
                    continue
                
                print(f"Visite: {url} (profondeur: {depth})")
                
                # Soumettre la tâche de récupération
                future = executor.submit(self.fetch_page, url)
                future_to_url[future] = (url, depth)
                
                # Traiter les futures complétés
                for future in concurrent.futures.as_completed(future_to_url):
                    url, depth = future_to_url.pop(future)
                    self.visited_urls.add(url)
                    
                    try:
                        html_content = future.result()
                        
                        if html_content:
                            # Vérifier si cette URL contient 'id='
                            if self.contains_id_param(url):
                                self.urls_with_id.add(url)
                                print(f"✓ URL avec 'id=' trouvée: {url}")
                            
                            # Si on n'a pas atteint la profondeur max, extraire plus d'URLs
                            if depth < self.max_depth:
                                new_urls = self.extract_urls_from_page(url, html_content)
                                
                                for new_url in new_urls:
                                    if (new_url not in self.visited_urls and 
                                        new_url not in [u for u, _ in queue]):
                                        queue.append((new_url, depth + 1))
                                        print(f"  Nouvelle URL ajoutée: {new_url}")
                    
                    except Exception as e:
                        print(f"Erreur lors du traitement de {url}: {e}")
                
                # Petite pause pour éviter de surcharger le serveur
                time.sleep(0.1)
    
    def save_to_file(self, filename="resulturl.txt"):
        """Sauvegarde les URLs trouvées dans un fichier"""
        try:
            with open(filename, 'w', encoding='utf-8') as file:
                file.write(f"URLs avec 'id=' trouvées ({len(self.urls_with_id)} résultats):\n")
                file.write("=" * 80 + "\n\n")
                
                for url in sorted(self.urls_with_id):
                    file.write(f"{url}\n")
                
                file.write(f"\n\nTotal: {len(self.urls_with_id)} URLs trouvées.\n")
            
            print(f"\n✓ {len(self.urls_with_id)} URLs ont été sauvegardées dans '{filename}'")
            return True
        except Exception as e:
            print(f"Erreur lors de la sauvegarde: {e}")
            return False

def main():
    """Fonction principale"""
    print("""
    ███████╗██╗██████╗ ██╗     ███████╗
    ██╔════╝██║██╔══██╗██║     ██╔════╝
    █████╗  ██║██████╔╝██║     ███████╗
    ██╔══╝  ██║██╔══██╗██║     ╚════██║
    ██║     ██║██║  ██║███████╗███████║
    ╚═╝     ╚═╝╚═╝  ╚═╝╚══════╝╚══════╝
    Scraper d'URLs avec paramètre 'id'
    """)
    
    # Demander l'URL de départ
    start_url = input("Entrez l'URL de départ (ex: https://example.com): ").strip()
    
    if not start_url:
        start_url = "https://example.com"  # URL par défaut
        print(f"Utilisation de l'URL par défaut: {start_url}")
    
    # Configuration
    max_urls = 1000
    max_depth = 2
    
    # Créer et exécuter le scraper
    scraper = URLScraper(
        start_url=start_url,
        max_urls=max_urls,
        max_depth=max_depth,
        timeout=10
    )
    
    print(f"\nDémarrage du crawl...")
    print(f"URL de départ: {start_url}")
    print(f"Maximum d'URLs: {max_urls}")
    print(f"Profondeur max: {max_depth}")
    print("-" * 50)
    
    try:
        # Démarrer le crawl
        scraper.crawl()
        
        # Afficher les résultats
        print(f"\n{'='*50}")
        print(f"Crawl terminé!")
        print(f"URLs visitées: {len(scraper.visited_urls)}")
        print(f"URLs avec 'id=' trouvées: {len(scraper.urls_with_id)}")
        
        # Afficher quelques exemples
        if scraper.urls_with_id:
            print(f"\nExemples d'URLs trouvées:")
            for i, url in enumerate(list(scraper.urls_with_id)[:5], 1):
                print(f"{i}. {url}")
        
        # Sauvegarder dans un fichier
        scraper.save_to_file("resulturl.txt")
        
    except KeyboardInterrupt:
        print("\n\nCrawl interrompu par l'utilisateur.")
        print(f"URLs trouvées jusqu'à présent: {len(scraper.urls_with_id)}")
        scraper.save_to_file("resulturl_partial.txt")
    except Exception as e:
        print(f"\nErreur lors du crawl: {e}")
        scraper.save_to_file("resulturl_error.txt")

if __name__ == "__main__":
    # Installation des dépendances si nécessaire
    try:
        import requests
        import bs4
    except ImportError:
        print("Installation des dépendances nécessaires...")
        import subprocess
        import sys
        subprocess.check_call([sys.executable, "-m", "pip", "install", "requests", "beautifulsoup4"])
        print("Dépendances installées avec succès!")
    
    main()