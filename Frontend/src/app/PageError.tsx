import { Result } from 'antd';
import { Button } from '@/components';

/** Shown instead of a page that failed to open. */
export function PageError() {
  return (
    <Result
      status="warning"
      title="This page could not be opened"
      subTitle="PAMX may have just been updated, or the connection was lost. Load it again."
      extra={
        <Button variant="primary" onClick={() => window.location.reload()}>
          Load again
        </Button>
      }
    />
  );
}

export default PageError;
