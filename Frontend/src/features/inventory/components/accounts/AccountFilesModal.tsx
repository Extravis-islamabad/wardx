import { DeleteOutlined, UploadOutlined } from '@ant-design/icons';
import { Alert, Button as AntdButton, Modal, Popconfirm, Table, Tooltip, Upload } from 'antd';
import { Box, Button, ErrorState, ModalFooter, ModalTitle } from '@/components';
import { useAccountFiles, useChangeAccountFiles } from '@/features/inventory/hooks';
import { MAX_FILE_BYTES, type Account, type AccountFile } from '@/services/inventory-services';
import { fmtBytes, fmtTime } from '@/utils/format';
import { notify } from '@/utils/notify';

interface Props {
  account: Account;
  /** May add and delete. */
  canManage: boolean;
  onClose: () => void;
}

/** The files kept with an account: their names, adding and deleting. Reading one takes a check-out. */
export function AccountFilesModal({ account, canManage, onClose }: Props) {
  const files = useAccountFiles(account.id);
  const { add, remove } = useChangeAccountFiles(account.id);

  const upload = async (file: File) => {
    if (file.size > MAX_FILE_BYTES) {
      notify.error(`${file.name} is larger than ${fmtBytes(MAX_FILE_BYTES)}`);
      return;
    }
    try {
      await add.mutateAsync(file);
      notify.success(`${file.name} stored`);
    } catch {
      // apiClient's interceptor already toasted the failure.
    }
  };

  return (
    <Modal
      open
      title={<ModalTitle>{`Files of ${account.username}@${account.target?.name}`}</ModalTitle>}
      onCancel={onClose}
      footer={null}
      width={680}
    >
      <Box className="px-2 border-0">
        <Alert
          className="!mb-3"
          type="info"
          showIcon
          title="Encrypted like the password. To open a file, get access to the credential: the files are listed with its password."
        />
        {files.isError ? (
          <ErrorState error={files.error} onRetry={() => void files.refetch()} />
        ) : (
          <Table<AccountFile>
            size="small"
            rowKey="id"
            loading={files.isLoading}
            dataSource={files.data}
            pagination={false}
            scroll={{ x: 'max-content' }}
            locale={{ emptyText: 'No files yet' }}
            columns={[
              {
                title: 'Name',
                dataIndex: 'name',
                render: (name: string, f) => <Tooltip title={`SHA-256 ${f.sha256}`}>{name}</Tooltip>,
              },
              { title: 'Size', dataIndex: 'size', render: fmtBytes },
              { title: 'Added', dataIndex: 'created_at', render: (at: string, f) => `${fmtTime(at)}${f.uploaded_by ? ` by ${f.uploaded_by}` : ''}` },
              ...(canManage
                ? [
                    {
                      key: 'delete',
                      render: (_: unknown, f: AccountFile) => (
                        <Popconfirm
                          title={`Delete ${f.name}?`}
                          description="It cannot be brought back."
                          okText="Delete"
                          okButtonProps={{ danger: true }}
                          onConfirm={() => remove.mutateAsync(f.id).catch(() => undefined)}
                        >
                          <AntdButton type="text" danger size="small" icon={<DeleteOutlined />} aria-label={`Delete ${f.name}`} />
                        </Popconfirm>
                      ),
                    },
                  ]
                : []),
            ]}
          />
        )}
        <ModalFooter>
          <Button variant="admin" size="small" onClick={onClose}>
            Close
          </Button>
          {canManage && (
            <Upload
              showUploadList={false}
              beforeUpload={(file) => {
                void upload(file);
                return false;
              }}
            >
              <Button variant="primary" size="small" icon={<UploadOutlined />} loading={add.isPending}>
                Add a file
              </Button>
            </Upload>
          )}
        </ModalFooter>
      </Box>
    </Modal>
  );
}

export default AccountFilesModal;
