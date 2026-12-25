type Props = { messaggio: string; onRiprova?: () => void };

export function Avviso({ messaggio, onRiprova }: Props) {
  return (
    <div className="avviso" role="alert">
      <p>{messaggio}</p>
      {onRiprova && (
        <button type="button" className="secondario" onClick={onRiprova}>
          Riprova
        </button>
      )}
    </div>
  );
}
