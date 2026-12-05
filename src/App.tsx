function App() {
  return (
    <main className="min-h-screen bg-slate-50 text-slate-950">
      <div className="mx-auto flex min-h-screen max-w-5xl items-center px-6 py-12">
        <section
          aria-labelledby="brief-ready-title"
          className="w-full border border-slate-200 bg-white px-6 py-8 shadow-sm sm:px-10 sm:py-12"
        >
          <p className="text-sm font-semibold uppercase tracking-[0.18em] text-sky-700">
            Brief Ready
          </p>
          <h1
            id="brief-ready-title"
            className="mt-3 max-w-3xl text-3xl font-semibold tracking-tight sm:text-5xl"
          >
            Turn project ideas into clear requirements.
          </h1>
          <p className="mt-5 max-w-2xl text-base leading-7 text-slate-600">
            The frontend foundation is ready for the approved product workflow.
          </p>
        </section>
      </div>
    </main>
  );
}

export default App;
