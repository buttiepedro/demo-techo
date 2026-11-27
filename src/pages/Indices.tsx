import { PageHeader } from '../components/Layout'
import { ConsultaICC } from '../components/ConsultaICC'
import { TasaPunitorio } from '../components/TasaPunitorio'

export default function Indices() {
  return (
    <div>
      <PageHeader
        title="Índices ICC"
        subtitle="Consultá el ICC oficial y registrá la tasa de punitorios."
      />
      <ConsultaICC />
      <TasaPunitorio />
    </div>
  )
}
