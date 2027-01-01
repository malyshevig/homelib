import { BrowserRouter, Routes, Route, NavLink } from "react-router-dom";
import BooksPage from "./pages/BooksPage.jsx";
import SemanticSearchPage from "./pages/SemanticSearchPage.jsx";
import AuthorsPage from "./pages/AuthorsPage.jsx";
import PublishersPage from "./pages/PublishersPage.jsx";
import BookCardPage from "./pages/BookCardPage.jsx";
import NoMetadataPage from "./pages/NoMetadataPage.jsx";

export default function App() {
  return (
    <BrowserRouter>
      <nav className="nav">
        <span className="brand">Домашняя библиотека</span>
        <NavLink to="/" end>Книги</NavLink>
        <NavLink to="/semantic">Поиск по смыслу</NavLink>
        <NavLink to="/authors">Авторы</NavLink>
        <NavLink to="/publishers">Издательства</NavLink>
        <NavLink to="/no-metadata">Без метаданных</NavLink>
      </nav>
      <main className="main">
        <Routes>
          <Route path="/" element={<BooksPage />} />
          <Route path="/semantic" element={<SemanticSearchPage />} />
          <Route path="/authors" element={<AuthorsPage />} />
          <Route path="/publishers" element={<PublishersPage />} />
          <Route path="/no-metadata" element={<NoMetadataPage />} />
          <Route path="/books/:sha256" element={<BookCardPage />} />
        </Routes>
      </main>
    </BrowserRouter>
  );
}