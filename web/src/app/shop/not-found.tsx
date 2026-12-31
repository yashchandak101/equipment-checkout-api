/** For a wrong address, and for a shop that its owner closed. Nobody has to know which one. */
export default function NotFound() {
  return (
    <main className="mx-auto flex min-h-dvh max-w-md flex-col justify-center px-4 py-16">
      <h1 className="title text-4xl">There's no shop here</h1>
      <p className="mt-4 text-base text-soft">
        It may be closed for now. If you've rented something already, the link in your email still
        works.
      </p>
    </main>
  );
}
